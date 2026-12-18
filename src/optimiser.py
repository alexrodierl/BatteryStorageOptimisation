"""
The battery optimiser: one day (or any run of periods) of trading, solved as a linear
programme, with frequency-response reserve stacked on it if asked, and the rule-based
baseline it is compared with.

Every other module schedules the battery through these functions, so the energy
balance and the profit accounting are written once (next_soc, schedule_profit, _solve).
The command line for single days is battery_lp.py; charts are in plotting.py.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from battery import DEFAULT_BATTERY, Battery
from config import load_section

# ---------------------------------------------------------------------------
# 1. Parameters. The battery is a `Battery` (battery.py) passed to every model;
#    the reference design and the wear charge are read from config/assumptions.toml.
# ---------------------------------------------------------------------------
DT = 1.0             # default period length, hours: 1 for the sample day.
                     # Real GB data uses 0.5 (half-hours); Spain is 0.25 since Oct 2025.
DT_GB = 0.5
DEGRADATION_COST = load_section("dispatch", ["degradation_cost"])["degradation_cost"]
                          # GBP per MWh discharged (grid side): wear on the cells
RESERVE_DURATION_H = load_section("reserve", ["duration_h"])["duration_h"]
                          # hours the battery must sustain its full reserved power

SIMULTANEOUS_TOL = 1e-3   # MW: charge and discharge both above this in one period count as simultaneous


# ---------------------------------------------------------------------------
# 2. The linear programme
# ---------------------------------------------------------------------------
def next_soc(soc_prev: float | np.ndarray, c: float | np.ndarray, d: float | np.ndarray,
             dt: float, battery: Battery = DEFAULT_BATTERY) -> float | np.ndarray:
    """
    Energy balance for one period (MWh):  s_t = s_{t-1} + eta_c * c_t * dt - d_t * dt / eta_d.

    optimise() writes the same equation as rows of its constraint matrix; anything that
    simulates or checks a schedule uses this function, so the rule has one definition.
    """
    return soc_prev + battery.eta_c * c * dt - d * dt / battery.eta_d


def schedule_profit(prices: np.ndarray, c: np.ndarray, d: np.ndarray, dt: float,
                    deg_cost: float = DEGRADATION_COST) -> float:
    """Trading revenue minus degradation:  sum_t (p_t * (d_t - c_t) - deg_cost * d_t) * dt."""
    return float(np.sum((prices * (d - c) - deg_cost * d) * dt))


def optimise(prices: np.ndarray, dt: float = DT, deg_cost: float = DEGRADATION_COST,
             soc_start: float | None = None, soc_end: float | None | Literal["start"] = "start",
             terminal_value: float = 0.0, battery: Battery = DEFAULT_BATTERY,
             ) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """
    Decision variables, stacked into one vector x of length 3T:
        c_t  charging power (MW)      t = 0..T-1
        d_t  discharging power (MW)
        s_t  state of charge at the END of period t (MWh)

    Maximise   sum_t  (p_t * (d_t - c_t) - deg_cost * d_t) * dt  +  terminal_value * s_{T-1}
               (revenue - cost - wear, plus what the charge left at the end is worth)
    subject to
        s_t = s_{t-1} + eta_c * c_t * dt - d_t * dt / eta_d   with s_{-1} = soc_start
        s_{T-1} = soc_end            (omitted when soc_end is None: end anywhere)
        0 <= c_t, d_t <= power_mw,   0 <= s_t <= energy_mwh      (from `battery`)

    The defaults make one self-contained day: start half full (soc_start None) and
    finish where it started (soc_end "start"), so the day
    cannot sell energy it was given. The backtest passes soc_end=None and carries
    the final charge into the next day instead, with terminal_value (GBP per MWh in
    store, see stored_energy_value()) so that charge is not treated as worthless.
    The returned profit is the trading profit alone: terminal_value steers the
    schedule but is not cash.

    Degradation and simultaneous charge/discharge: running c and d together in one
    period while keeping s unchanged (d = eta_rt * c) wastes (1 - eta_rt) * c * dt of
    energy, which pays when p_t < 0. Reducing c by e and d by eta_rt * e keeps every
    s_t the same and changes profit by  e * dt * (p_t * (1 - eta_rt) + deg_cost * eta_rt),
    so whenever  p_t > -deg_cost * eta_rt / (1 - eta_rt)  (-111 at 12.3 GBP/MWh and 90 %)
    no optimum does both. Below that price it still can, so if the LP's answer charges
    and discharges in the same period, _solve() solves again with a binary variable per
    period that allows only one of the two (a MILP; see _exclusive()).

    linprog MINIMISES, so we hand it the negative of the profit.
    """
    start = battery.soc_0 if soc_start is None else soc_start
    end = start if soc_end == "start" else soc_end
    res = _solve(prices, dt, deg_cost, start, end, terminal_value, battery)
    T = len(prices)
    x = np.round(res.x, 6) + 0.0      # tidy solver noise such as -0.0 or 1e-12
    c, d, s = x[:T], x[T:2 * T], x[2 * T:]
    return c, d, s, schedule_profit(prices, c, d, dt, deg_cost)


def stored_energy_value(prices: np.ndarray, dt: float = DT, deg_cost: float = DEGRADATION_COST,
                        soc: float | None = None, battery: Battery = DEFAULT_BATTERY) -> float:
    """
    Marginal value of charge at the start of a day (GBP per MWh in store): dV/ds_{-1},
    where V(s_{-1}) is the best profit that day can make starting from s_{-1}.

    It is the shadow price (dual value) of the first energy-balance row, whose
    right-hand side is s_{-1}; linprog reports dCost/db and profit is -cost, so the
    value is minus that marginal. V is concave and piecewise linear in s_{-1}
    (each extra MWh is sold in a worse period or spares a worse purchase), so the
    value depends on `soc`; mid-range (None) is the default.

    Typical size: one MWh in store spares buying 1/eta_c MWh in the day's cheapest
    useful period, so the value is near p_cheap / eta_c, not the day's mean price.
    """
    res = _solve(prices, dt, deg_cost, battery.soc_0 if soc is None else soc, None, 0.0, battery,
                 exclusive=False)                 # a MILP has no dual values
    return float(-res.eqlin.marginals[0])


def _solve(prices: np.ndarray, dt: float, deg_cost: float, soc_start: float,
           soc_end: float | None, terminal_value: float, battery: Battery,
           reserve: "Reserve | None" = None, exclusive: bool = True):
    """
    Build and solve the LP described in optimise(), or with `reserve` the stacked LP
    described in optimise_stacked(); returns scipy's OptimizeResult. With exclusive=True,
    an answer that charges and discharges in the same period is replaced by the MILP
    that forbids it (_exclusive()); x then holds the same variables as the LP's.
    """
    T = len(prices)
    C, D, S = 0, T, 2 * T             # where each block starts inside x; the reserve
                                      # blocks (stacked LP) follow at 3T and 4T
    n_var = 5 * T if reserve is not None else 3 * T

    # Objective: minimise  sum p_t*c_t*dt + (deg_cost - p_t)*d_t*dt - terminal_value*s_{T-1}
    #            (stacked: also minus the availability payments  pi_t * r_t * dt)
    cost = np.concatenate([prices * dt, (deg_cost - prices) * dt, np.zeros(T)])
    cost[S + T - 1] = -terminal_value
    if reserve is not None:
        cost = np.concatenate([cost, -reserve.low * dt, -reserve.high * dt])

    # Equality constraints  A_eq @ x = b_eq   (T balance rows + optional terminal row)
    n_rows = T + (soc_end is not None)
    A_eq = np.zeros((n_rows, n_var))
    b_eq = np.zeros(n_rows)
    for t in range(T):
        # s_t - s_{t-1} - eta_c*dt*c_t + (dt/eta_d)*d_t = 0
        A_eq[t, S + t] = 1.0
        A_eq[t, C + t] = -battery.eta_c * dt
        A_eq[t, D + t] = dt / battery.eta_d
        if t == 0:
            b_eq[t] = soc_start        # s_{-1} is the known starting charge
        else:
            A_eq[t, S + t - 1] = -1.0
    if soc_end is not None:
        A_eq[T, S + T - 1] = 1.0       # terminal condition
        b_eq[T] = soc_end

    p_max, e_max = battery.power_mw, battery.energy_mwh
    bounds = [(0, p_max)] * T + [(0, p_max)] * T + [(0, e_max)] * T
    A_ub = b_ub = None
    if reserve is not None:
        bounds += [(0, p_max)] * (2 * T)
        A_block = block_rows(reserve.blocks)
        A_eq, b_eq = np.vstack([A_eq, A_block]), np.concatenate([b_eq, np.zeros(len(A_block))])
        A_ub, b_ub = reserve_power_rows(T, battery)
        if reserve.headroom:
            A_h, b_h = reserve_headroom(T, soc_start, reserve.duration_h, battery)
            A_ub, b_ub = np.vstack([A_ub, A_h]), np.concatenate([b_ub, b_h])

    res = linprog(cost, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(res.message)
    if exclusive and np.any(np.minimum(res.x[C:C + T], res.x[D:D + T]) > SIMULTANEOUS_TOL):
        return _exclusive(cost, A_ub, b_ub, A_eq, b_eq, bounds, T, p_max)
    return res


def _exclusive(cost: np.ndarray, A_ub: np.ndarray | None, b_ub: np.ndarray | None,
               A_eq: np.ndarray, b_eq: np.ndarray, bounds: list[tuple[float, float]],
               T: int, p_max: float):
    """
    The LP of _solve() plus one binary u_t per period (1 = may charge, 0 = may discharge):
        c_t <= P u_t,    d_t <= P (1 - u_t)
    solved with scipy.optimize.milp (HiGHS branch and bound). The binaries are appended
    after the LP's variables and dropped from the returned x.
    """
    n_var = len(cost)
    rows = np.zeros((2 * T, n_var + T))
    for t in range(T):
        rows[t, t], rows[t, n_var + t] = 1.0, -p_max                # c_t - P u_t <= 0
        rows[T + t, T + t], rows[T + t, n_var + t] = 1.0, p_max     # d_t + P u_t <= P
    pad = np.zeros((len(A_eq), T))
    constraints = [LinearConstraint(np.hstack([A_eq, pad]), b_eq, b_eq),
                   LinearConstraint(rows, -np.inf, np.r_[np.zeros(T), np.full(T, p_max)])]
    if A_ub is not None:
        constraints.append(LinearConstraint(np.hstack([A_ub, np.zeros((len(A_ub), T))]), -np.inf, b_ub))
    lower, upper = np.array(bounds + [(0, 1)] * T, dtype=float).T
    res = milp(np.r_[cost, np.zeros(T)], integrality=np.r_[np.zeros(n_var), np.ones(T)],
               bounds=Bounds(lower, upper), constraints=constraints)
    if not res.success:
        raise RuntimeError(res.message)
    res.x = res.x[:n_var]
    return res


# ---------------------------------------------------------------------------
# 2b. Revenue stacking: arbitrage plus frequency-response availability
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Reserve:
    """
    One day of a frequency-response service (GB Dynamic Containment) as the LP sees it.

    low:  availability price of DC Low, GBP per MW per hour. The battery must be ready
          to DISCHARGE its reserved power r_low when frequency falls.
    high: availability price of DC High, GBP per MW per hour. The battery must be ready
          to CHARGE at its reserved power r_high when frequency rises.
    blocks: contract block of each period (equal ids = same block). DC is bought in
          4-hour EFA blocks, so the reserved power is constant within a block.
    duration_h: hours the battery must be able to sustain its full reserved power.
    headroom: False leaves out the state-of-charge headroom rows. The LP is then a
          relaxation (reserve competes for power only); stacking.py uses it only to
          measure what the headroom costs.
    """
    low: np.ndarray
    high: np.ndarray
    blocks: np.ndarray
    duration_h: float = RESERVE_DURATION_H
    headroom: bool = True

    def __post_init__(self) -> None:
        if not len(self.low) == len(self.high) == len(self.blocks):
            raise ValueError("low, high and blocks must have one value per period")


def reserve_revenue(price: np.ndarray, reserved_mw: np.ndarray, dt: float) -> float:
    """Availability payment, GBP:  sum_t price_t * r_t * dt  (price in GBP per MW per hour)."""
    return float(np.sum(price * reserved_mw * dt))


def optimise_stacked(prices: np.ndarray, reserve: Reserve, dt: float = DT,
                     deg_cost: float = DEGRADATION_COST, soc_start: float | None = None,
                     soc_end: float | None | Literal["start"] = "start",
                     terminal_value: float = 0.0, battery: Battery = DEFAULT_BATTERY,
                     ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """
    Arbitrage and frequency-response availability in one LP. Each period the battery
    splits its power between trading (c_t, d_t) and reserved availability (r_low_t,
    r_high_t). Variables x = [c, d, s, r_low, r_high], each of length T.

    Maximise   sum_t ( p_t (d_t - c_t) - k d_t + pi_low_t r_low_t + pi_high_t r_high_t ) dt
    subject to the energy balance and limits of optimise(), and
        d_t + r_low_t  <= P      power: a full DC Low call adds r_low_t to the discharge
        c_t + r_high_t <= P      power: a full DC High call adds r_high_t to the charge
        r_t = r_{t-1}            when t and t-1 are in the same contract block
        state-of-charge headroom (reserve_headroom()): the battery must hold enough
        energy to deliver r_low_t, and enough empty room to absorb r_high_t, for
        duration_h hours, at every moment of period t.

    Availability is paid for being ready; the energy actually delivered when frequency
    moves is small and is not modelled (TECHNICAL_DEBT.md). soc_start, soc_end and
    terminal_value work as in optimise(). Returns (c, d, s, r_low, r_high, profit) with
    profit = trading profit after wear + availability payments.
    """
    start = battery.soc_0 if soc_start is None else soc_start
    end = start if soc_end == "start" else soc_end
    res = _solve(prices, dt, deg_cost, start, end, terminal_value, battery, reserve)
    T = len(prices)
    x = np.round(res.x, 6) + 0.0
    c, d, s, r_low, r_high = (x[i * T:(i + 1) * T] for i in range(5))
    profit = (schedule_profit(prices, c, d, dt, deg_cost) + reserve_revenue(reserve.low, r_low, dt)
              + reserve_revenue(reserve.high, r_high, dt))
    return c, d, s, r_low, r_high, profit


def reserve_power_rows(T: int, battery: Battery = DEFAULT_BATTERY) -> tuple[np.ndarray, np.ndarray]:
    """A @ x <= b for  d_t + r_low_t <= P  and  c_t + r_high_t <= P  (2T rows)."""
    C, D, RL, RH = 0, T, 3 * T, 4 * T
    A = np.zeros((2 * T, 5 * T))
    for t in range(T):
        A[t, D + t] = A[t, RL + t] = 1.0
        A[T + t, C + t] = A[T + t, RH + t] = 1.0
    return A, np.full(2 * T, battery.power_mw)


def block_rows(blocks: np.ndarray) -> np.ndarray:
    """A_eq rows  r_t - r_{t-1} = 0  for r_low and r_high wherever period t continues a block."""
    T = len(blocks)
    RL, RH = 3 * T, 4 * T
    same = [t for t in range(1, T) if blocks[t] == blocks[t - 1]]
    A = np.zeros((2 * len(same), 5 * T))
    for i, t in enumerate(same):
        for j, start in enumerate((RL, RH)):
            A[2 * i + j, start + t] = 1.0
            A[2 * i + j, start + t - 1] = -1.0
    return A


def _headroom_per_mw(duration_h: float, battery: Battery) -> tuple[float, float]:
    """MWh the store must hold per MW of DC Low, and MWh of room per MW of DC High."""
    return duration_h / battery.eta_d, battery.eta_c * duration_h


def headroom_band(r_low: np.ndarray, r_high: np.ndarray, duration_h: float,
                  battery: Battery = DEFAULT_BATTERY) -> tuple[np.ndarray, np.ndarray]:
    """
    The state of charge each period's reserve allows (MWh), as in reserve_headroom():
    at least (duration_h / eta_d) r_low_t, at most energy_mwh - eta_c duration_h r_high_t.
    Returns (floor, ceiling); a schedule meets the headroom when s_{t-1} and s_t lie
    within period t's band.
    """
    need_low, need_high = _headroom_per_mw(duration_h, battery)
    return need_low * np.asarray(r_low), battery.energy_mwh - need_high * np.asarray(r_high)


def reserve_headroom(T: int, soc_start: float, duration_h: float,
                     battery: Battery = DEFAULT_BATTERY) -> tuple[np.ndarray, np.ndarray]:
    """
    State-of-charge headroom for reserved power: A @ x <= b with 4T rows, where
    x = [c, d, s, r_low, r_high] (s_t at 2T + t, r_low_t at 3T + t, r_high_t at 4T + t).

    Delivering r_low_t for duration_h hours takes r_low_t * duration_h / eta_d MWh out
    of the store, so that much must be in it; absorbing r_high_t for duration_h hours
    puts eta_c * r_high_t * duration_h MWh in, so that much room must be free:

        (duration_h / eta_d) r_low_t  - s      <= 0
        eta_c duration_h r_high_t     + s      <= energy_mwh      for s = s_{t-1} and s = s_t

    Within a period the charge moves in a straight line from s_{t-1} to s_t, so its
    lowest and highest points are the two ends: checking both covers every moment.
    For t = 0, s_{-1} = soc_start is a number, so it moves to the right-hand side.
    Rows: [0, T) energy at the end, [T, 2T) energy at the start, [2T, 3T) room at the
    end, [3T, 4T) room at the start of each period.
    """
    S, RL, RH = 2 * T, 3 * T, 4 * T
    need_low, need_high = _headroom_per_mw(duration_h, battery)
    e_max = battery.energy_mwh
    A = np.zeros((4 * T, 5 * T))
    b = np.zeros(4 * T)
    for t in range(T):
        end_low, start_low, end_high, start_high = t, T + t, 2 * T + t, 3 * T + t
        A[end_low, RL + t], A[end_low, S + t] = need_low, -1.0
        A[start_low, RL + t] = need_low
        A[end_high, RH + t], A[end_high, S + t] = need_high, 1.0
        b[end_high] = e_max
        A[start_high, RH + t] = need_high
        if t == 0:
            b[start_low] = soc_start                   # need_low r_low_0 <= s_{-1}
            b[start_high] = e_max - soc_start          # need_high r_high_0 <= E - s_{-1}
        else:
            A[start_low, S + t - 1] = -1.0
            A[start_high, S + t - 1] = 1.0
            b[start_high] = e_max
    return A, b


# ---------------------------------------------------------------------------
# 3. A simple rule to beat
# ---------------------------------------------------------------------------
def naive_schedule(prices: np.ndarray, dt: float = DT, deg_cost: float = DEGRADATION_COST,
                   soc_start: float | None = None, battery: Battery = DEFAULT_BATTERY,
                   ) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """
    Rule-of-thumb baseline that uses the whole battery. Returns (c, d, s, profit) like optimise().

    Mark the n cheapest periods "charge" and the n dearest "discharge", with
        n = ceil(energy / (eta_c * power * dt))     enough periods to fill from empty.
    Pair the i-th cheapest with the i-th dearest and keep the pair only if storing
    1 MWh pays after losses and wear: buying it costs p_low / eta_c, selling returns
    eta_d MWh at p_high and wears the cells by deg_cost per MWh discharged, so
        eta_d * (p_high - deg_cost) - p_low / eta_c > 0.
    Then walk through the day in order at full power, stopping when the battery is
    full or empty. If the dear periods come first it sells what it holds and refills
    later; if the cheap ones come first it fills, then sells. The rule does not look
    ahead, so a charge period that finds the battery full, or a sale that finds it
    empty, is wasted. The day ends wherever the rule leaves it, and the backtest
    carries that charge into the next day.
    """
    T = len(prices)
    b = battery
    n = int(np.ceil(b.energy_mwh / (b.eta_c * b.power_mw * dt)))
    if 2 * n > T:
        raise ValueError(f"naive_schedule needs at least {2 * n} periods, got {T}")
    order = np.argsort(prices, kind="stable")
    low, high = order[:n], order[::-1][:n]                     # cheapest and dearest, paired
    pays = b.eta_d * (prices[high] - deg_cost) - prices[low] / b.eta_c > 0
    charge = np.isin(np.arange(T), low[pays])
    discharge = np.isin(np.arange(T), high[pays])

    c, d, s = np.zeros(T), np.zeros(T), np.zeros(T)
    soc = b.soc_0 if soc_start is None else soc_start
    for t in range(T):
        if charge[t]:
            c[t] = max(0.0, min(b.power_mw, (b.energy_mwh - soc) / (b.eta_c * dt)))
        elif discharge[t]:
            d[t] = max(0.0, min(b.power_mw, soc * b.eta_d / dt))
        soc = next_soc(soc, c[t], d[t], dt, b)
        s[t] = soc
    return c, d, s, schedule_profit(prices, c, d, dt, deg_cost)
