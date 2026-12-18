"""
Battery arbitrage on one day of day-ahead prices, solved as a linear programme.

Stage 4 starter for the Battery Energy Trading project.
Run:  python src/battery_lp.py                      (built-in sample day, hourly)
      python src/battery_lp.py prices.csv           (one price per line, hourly)
      python src/battery_lp.py --date 2025-06-21    (real GB half-hourly prices, Elexon)
      python src/battery_lp.py --sample-days        (five chosen 2025 days)

Charts are saved in results/.

Requires: see requirements.txt
"""

import argparse
from pathlib import Path
from typing import Literal

import numpy as np
from matplotlib.figure import Figure     # no pyplot: no global state or window
from scipy.optimize import linprog

from battery import DEFAULT_BATTERY, Battery
from config import load_section
from data import fetch_prices, prices_for_day

# ---------------------------------------------------------------------------
# 1. Parameters. The battery is a `Battery` (battery.py) passed to every model;
#    the reference design and the wear charge are read from config/assumptions.toml.
# ---------------------------------------------------------------------------
DT = 1.0             # default period length, hours: 1 for the sample day.
                     # Real GB data uses 0.5 (half-hours); Spain is 0.25 since Oct 2025.
DT_GB = 0.5
DEGRADATION_COST = load_section("dispatch", ["degradation_cost"])["degradation_cost"]
                          # GBP per MWh discharged (grid side): wear on the cells

RESULTS = Path(__file__).resolve().parent.parent / "results"

# Five 2025 days chosen to show different conditions. Two are clock-change days
# (46 and 50 half-hours), which check that nothing assumes 48 periods.
SAMPLE_DAYS = {
    "2025-01-15": "winter weekday",
    "2025-03-30": "clocks go forward (46 periods)",
    "2025-06-21": "midsummer Saturday, strong solar",
    "2025-10-26": "clocks go back (50 periods)",
    "2025-12-10": "winter weekday",
}

# ---------------------------------------------------------------------------
# 2. Prices
# ---------------------------------------------------------------------------
# SAMPLE DATA - made up, but shaped like a winter GB day (cheap overnight,
# solar dip around midday, evening peak). Replace with real data from Elexon
# or OMIE as soon as you can (see the plan).
SAMPLE_PRICES = np.array([
    62, 58, 55, 53, 52, 56,      # 00:00-05:00  overnight trough
    70, 88, 95, 84, 72, 60,      # 06:00-11:00  morning ramp
    48, 41, 45, 58, 79, 118,     # 12:00-17:00  solar dip, then evening ramp
    135, 121, 98, 84, 74, 66,    # 18:00-23:00  evening peak
], dtype=float)


def load_prices(path: str | Path) -> np.ndarray:
    """One price per line. Blank lines and lines starting with # are ignored."""
    with open(path) as f:
        return np.array([float(x) for x in f if x.strip() and not x.startswith("#")])


# ---------------------------------------------------------------------------
# 3. The linear programme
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
    so whenever  p_t > -deg_cost * eta_rt / (1 - eta_rt)  (-90 at 10 GBP/MWh and 90 %)
    no optimum does both. Below that price it still can: only a binary variable (MILP)
    rules it out completely.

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
    res = _solve(prices, dt, deg_cost, battery.soc_0 if soc is None else soc, None, 0.0, battery)
    return float(-res.eqlin.marginals[0])


def _solve(prices: np.ndarray, dt: float, deg_cost: float, soc_start: float,
           soc_end: float | None, terminal_value: float, battery: Battery):
    """Build and solve the LP described in optimise(); returns scipy's OptimizeResult."""
    T = len(prices)
    C, D, S = 0, T, 2 * T             # where each block starts inside x

    # Objective: minimise  sum p_t*c_t*dt + (deg_cost - p_t)*d_t*dt - terminal_value*s_{T-1}
    cost = np.concatenate([prices * dt, (deg_cost - prices) * dt, np.zeros(T)])
    cost[S + T - 1] = -terminal_value

    # Equality constraints  A_eq @ x = b_eq   (T balance rows + optional terminal row)
    n_rows = T + (soc_end is not None)
    A_eq = np.zeros((n_rows, 3 * T))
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

    res = linprog(cost, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(res.message)
    return res


# ---------------------------------------------------------------------------
# 4. A simple rule to beat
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


# ---------------------------------------------------------------------------
# 5. Run and report
# ---------------------------------------------------------------------------
def report(prices: np.ndarray, dt: float, label: str, chart_path: Path) -> float:
    """Optimise one day, print the schedule and save a chart."""
    c, d, s, profit = optimise(prices, dt)

    print(f"\n=== {label} ===")
    print(f"Battery: {DEFAULT_BATTERY.power_mw:.0f} MW / {DEFAULT_BATTERY.energy_mwh:.0f} MWh, round-trip efficiency {DEFAULT_BATTERY.eta_rt:.0%}, "
          f"{len(prices)} periods of {dt * 60:.0f} min")
    print(f"{'t':>3} {'price':>7} {'charge':>7} {'disch':>7} {'SoC':>7}")
    for t in range(len(prices)):
        print(f"{t:>3} {prices[t]:>7.1f} {c[t]:>7.1f} {d[t]:>7.1f} {s[t]:>7.1f}")
    print(f"Optimal profit for the day: {profit:,.0f}  (after degradation at {DEGRADATION_COST:.0f} per MWh discharged)")
    print(f"Energy bought {c.sum()*dt:.1f} MWh, sold {d.sum()*dt:.1f} MWh")

    # The naive rule ends the day wherever it stops, so compare it with an LP that may too.
    # Both start empty, as on the backtest's first day, so neither sells energy it was given.
    _, _, s_naive, naive = naive_schedule(prices, dt, soc_start=0.0)
    lp_free = optimise(prices, dt, soc_start=0.0, soc_end=None)[3]
    ratio = f"LP captures {lp_free / naive:.2f}x as much" if naive > 0 else "rule stays idle"
    print(f"Starting empty, end of day free: LP {lp_free:,.0f}, naive rule {naive:,.0f} "
          f"(ends at {s_naive[-1]:.0f} MWh); {ratio}")

    plot_schedule(prices, c, d, s, dt, f"{label}: profit {profit:,.0f}", chart_path)
    return profit


def schedule_figure(prices: np.ndarray, c: np.ndarray, d: np.ndarray, s: np.ndarray, dt: float,
                    title: str, soc_start: float = DEFAULT_BATTERY.soc_0) -> Figure:
    """Prices, net discharge and state of charge for one day (a matplotlib Figure)."""
    hrs = np.arange(len(prices)) * dt
    edges = np.arange(len(prices) + 1) * dt
    fig = Figure(figsize=(9, 4))
    ax1 = fig.subplots()
    ax1.stairs(prices, edges, baseline=None, color="black", label="price")
    ax1.set_xlabel("hours elapsed since local midnight"); ax1.set_ylabel("price per MWh")
    ax2 = ax1.twinx()
    ax2.bar(hrs, d - c, width=dt, align="edge", alpha=0.4, label="net discharge (MW)")
    ax2.plot(edges, np.concatenate([[soc_start], s]), color="tab:green", label="state of charge (MWh)")
    ax2.set_ylabel("MW  /  MWh")
    ax1.set_title(title, fontsize=10)
    fig.legend(loc="upper center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    return fig


def plot_schedule(prices: np.ndarray, c: np.ndarray, d: np.ndarray, s: np.ndarray,
                  dt: float, title: str, path: Path) -> None:
    """Save `schedule_figure` for the reference battery to `path`."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    schedule_figure(prices, c, d, s, dt, title).savefig(path, dpi=150)
    print(f"Chart saved to {path}")


def gb_day(date: str) -> np.ndarray:
    """Real GB prices for one date (downloads that year once, then uses the cache)."""
    year = int(str(date)[:4])
    prices = fetch_prices(f"{year}-01-01", f"{year + 1}-01-01")
    return prices_for_day(prices, date)


def main() -> None:
    """Command line: the sample day, a price file, one GB date or the five sample days."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", help="file with one price per line (hourly)")
    ap.add_argument("--date", help="optimise one GB day from Elexon data, e.g. 2025-06-21")
    ap.add_argument("--sample-days", action="store_true", help="run the five SAMPLE_DAYS")
    args = ap.parse_args()

    if args.sample_days:
        total = 0.0
        for date, why in SAMPLE_DAYS.items():
            total += report(gb_day(date), DT_GB, f"GB {date} ({why})",
                            RESULTS / f"schedule_{date}.png")
        print(f"\nTotal over {len(SAMPLE_DAYS)} days: {total:,.0f}")
    elif args.date:
        report(gb_day(args.date), DT_GB, f"GB {args.date}", RESULTS / f"schedule_{args.date}.png")
    elif args.csv:
        report(load_prices(args.csv), DT, args.csv, RESULTS / "schedule_csv.png")
    else:
        report(SAMPLE_PRICES, DT, "Sample day (made up)", RESULTS / "schedule_sample.png")


if __name__ == "__main__":
    main()
