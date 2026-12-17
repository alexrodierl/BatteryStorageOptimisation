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

import numpy as np
from scipy.optimize import linprog

from data import fetch_prices, prices_for_day

# ---------------------------------------------------------------------------
# 1. Battery parameters  (a typical GB grid battery: "50 MW / 100 MWh", 2-hour)
# ---------------------------------------------------------------------------
E_MAX = 100.0        # energy capacity, MWh
P_MAX = 50.0         # max charge / discharge power, MW
ETA_RT = 0.90        # round-trip efficiency (energy out / energy in)
ETA_C = ETA_D = np.sqrt(ETA_RT)   # split losses equally between charging and discharging
SOC_0 = 0.5 * E_MAX  # start the day half full, and must finish at the same level
DT = 1.0             # default period length, hours: 1 for the sample day.
                     # Real GB data uses 0.5 (half-hours); Spain is 0.25 since Oct 2025.
DT_GB = 0.5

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
def optimise(prices: np.ndarray, dt: float = DT) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """
    Decision variables, stacked into one vector x of length 3T:
        c_t  charging power (MW)      t = 0..T-1
        d_t  discharging power (MW)
        s_t  state of charge at the END of period t (MWh)

    Maximise   sum_t  p_t * (d_t - c_t) * dt          (revenue minus cost)
    subject to
        s_t = s_{t-1} + ETA_C * c_t * dt - d_t * dt / ETA_D     (energy balance)
        s_{T-1} = SOC_0                                         (no free energy)
        0 <= c_t, d_t <= P_MAX,   0 <= s_t <= E_MAX             (physical limits)

    linprog MINIMISES, so we hand it the negative of the profit.
    """
    T = len(prices)
    C, D, S = 0, T, 2 * T             # where each block starts inside x

    # Objective: minimise  sum p_t*c_t*dt - p_t*d_t*dt   (zero weight on s)
    cost = np.concatenate([prices * dt, -prices * dt, np.zeros(T)])

    # Equality constraints  A_eq @ x = b_eq   (T balance rows + 1 terminal row)
    A_eq = np.zeros((T + 1, 3 * T))
    b_eq = np.zeros(T + 1)
    for t in range(T):
        # s_t - s_{t-1} - ETA_C*dt*c_t + (dt/ETA_D)*d_t = 0
        A_eq[t, S + t] = 1.0
        A_eq[t, C + t] = -ETA_C * dt
        A_eq[t, D + t] = dt / ETA_D
        if t == 0:
            b_eq[t] = SOC_0            # s_{-1} is the known starting charge
        else:
            A_eq[t, S + t - 1] = -1.0
    A_eq[T, S + T - 1] = 1.0           # terminal condition
    b_eq[T] = SOC_0

    bounds = [(0, P_MAX)] * T + [(0, P_MAX)] * T + [(0, E_MAX)] * T

    res = linprog(cost, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(res.message)

    x = np.round(res.x, 6) + 0.0      # tidy solver noise such as -0.0 or 1e-12
    c, d, s = x[C:D], x[D:S], x[S:]
    profit = -res.fun
    return c, d, s, profit


# ---------------------------------------------------------------------------
# 4. A simple rule to beat
# ---------------------------------------------------------------------------
def naive_schedule(prices: np.ndarray, dt: float = DT) -> float:
    """
    Rule-of-thumb baseline: buy in the n cheapest periods, sell in the n dearest.
    Returns the day's profit.

    Cycle depth is E_CYCLE = min(SOC_0, E_MAX - SOC_0) MWh of stored energy.
    Filling from empty is impossible from a half-full start: charging first
    overflows E_MAX, selling first drains below zero, and clipping leaves the
    day below SOC_0 (energy sold for free). Because stored energy in equals
    stored energy out and neither exceeds E_CYCLE, every running total stays
    within +/- E_CYCLE of SOC_0 in any order, so 0 <= s_t <= E_MAX and the day
    ends at SOC_0, as in the LP.

    n = ceil(E_CYCLE / (ETA_C * P_MAX * dt)) periods, each storing e = E_CYCLE / n.
    Losses as in the LP: buying e takes e / ETA_C from the grid and selling it
    delivers e * ETA_D. The i-th cheapest period is paired with the i-th dearest
    and the pair trades only if it pays, i.e. ETA_RT * p_high > p_low.
    """
    e_cycle = min(SOC_0, E_MAX - SOC_0)                        # MWh stored per day
    n = int(np.ceil(e_cycle / (ETA_C * P_MAX * dt)))
    if 2 * n > len(prices):
        raise ValueError(f"naive_schedule needs at least {2 * n} periods, got {len(prices)}")
    e = e_cycle / n                                            # MWh stored per period
    order = np.argsort(prices)
    low, high = prices[order[:n]], prices[order[::-1][:n]]     # cheapest and dearest, paired
    pair_profit = e * (ETA_D * high - low / ETA_C)
    return float(np.sum(np.maximum(pair_profit, 0.0)))


# ---------------------------------------------------------------------------
# 5. Run and report
# ---------------------------------------------------------------------------
def report(prices: np.ndarray, dt: float, label: str, chart_path: Path) -> float:
    """Optimise one day, print the schedule and save a chart."""
    c, d, s, profit = optimise(prices, dt)

    print(f"\n=== {label} ===")
    print(f"Battery: {P_MAX:.0f} MW / {E_MAX:.0f} MWh, round-trip efficiency {ETA_RT:.0%}, "
          f"{len(prices)} periods of {dt * 60:.0f} min")
    print(f"{'t':>3} {'price':>7} {'charge':>7} {'disch':>7} {'SoC':>7}")
    for t in range(len(prices)):
        print(f"{t:>3} {prices[t]:>7.1f} {c[t]:>7.1f} {d[t]:>7.1f} {s[t]:>7.1f}")
    print(f"Optimal profit for the day: {profit:,.0f}")
    print(f"Energy bought {c.sum()*dt:.1f} MWh, sold {d.sum()*dt:.1f} MWh")

    naive = naive_schedule(prices, dt)
    ratio = f"LP captures {profit / naive:.2f}x as much" if naive > 0 else "rule stays idle"
    print(f"Naive rule profit:          {naive:,.0f}  ({ratio})")

    plot_schedule(prices, c, d, s, dt, f"{label}: profit {profit:,.0f}", chart_path)
    return profit


def plot_schedule(prices: np.ndarray, c: np.ndarray, d: np.ndarray, s: np.ndarray,
                  dt: float, title: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")                        # write files; no window needed
    import matplotlib.pyplot as plt

    hrs = np.arange(len(prices)) * dt
    edges = np.arange(len(prices) + 1) * dt
    fig, ax1 = plt.subplots(figsize=(9, 4))
    ax1.stairs(prices, edges, baseline=None, color="black", label="price")
    ax1.set_xlabel("hours elapsed since local midnight"); ax1.set_ylabel("price per MWh")
    ax2 = ax1.twinx()
    ax2.bar(hrs, d - c, width=dt, align="edge", alpha=0.4, label="net discharge (MW)")
    ax2.plot(edges, np.concatenate([[SOC_0], s]), color="tab:green", label="state of charge (MWh)")
    ax2.set_ylabel("MW  /  MWh")
    ax1.set_title(title, fontsize=10)
    fig.legend(loc="upper center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


def gb_day(date: str) -> np.ndarray:
    """Real GB prices for one date (downloads that year once, then uses the cache)."""
    year = int(str(date)[:4])
    prices = fetch_prices(f"{year}-01-01", f"{year + 1}-01-01")
    return prices_for_day(prices, date)


def main() -> None:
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
