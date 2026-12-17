"""
Battery arbitrage on one day of day-ahead prices, solved as a linear programme.

Stage 4 starter for the Battery Energy Trading project.
Run:  python battery_lp.py                 (uses the built-in sample day)
      python battery_lp.py prices.csv      (one price per line, GBP/MWh or EUR/MWh)

Requires: numpy, scipy, matplotlib   ->   pip install numpy scipy matplotlib
"""

import sys
import numpy as np
from scipy.optimize import linprog

# ---------------------------------------------------------------------------
# 1. Battery parameters  (a typical GB grid battery: "50 MW / 100 MWh", 2-hour)
# ---------------------------------------------------------------------------
E_MAX = 100.0        # energy capacity, MWh
P_MAX = 50.0         # max charge / discharge power, MW
ETA_RT = 0.90        # round-trip efficiency (energy out / energy in)
ETA_C = ETA_D = np.sqrt(ETA_RT)   # split losses equally between charging and discharging
SOC_0 = 0.5 * E_MAX  # start the day half full, and must finish at the same level
DT = 1.0             # length of one period, hours (0.5 for GB half-hours, 0.25 for Spain since Oct 2025)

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


def load_prices(path):
    """One price per line. Blank lines and lines starting with # are ignored."""
    with open(path) as f:
        return np.array([float(x) for x in f if x.strip() and not x.startswith("#")])


# ---------------------------------------------------------------------------
# 3. The linear programme
# ---------------------------------------------------------------------------
def optimise(prices):
    """
    Decision variables, stacked into one vector x of length 3T:
        c_t  charging power (MW)      t = 0..T-1
        d_t  discharging power (MW)
        s_t  state of charge at the END of period t (MWh)

    Maximise   sum_t  p_t * (d_t - c_t) * DT          (revenue minus cost)
    subject to
        s_t = s_{t-1} + ETA_C * c_t * DT - d_t * DT / ETA_D     (energy balance)
        s_{T-1} = SOC_0                                         (no free energy)
        0 <= c_t, d_t <= P_MAX,   0 <= s_t <= E_MAX             (physical limits)

    linprog MINIMISES, so we hand it the negative of the profit.
    """
    T = len(prices)
    C, D, S = 0, T, 2 * T             # where each block starts inside x

    # Objective: minimise  sum p_t*c_t*DT - p_t*d_t*DT   (zero weight on s)
    cost = np.concatenate([prices * DT, -prices * DT, np.zeros(T)])

    # Equality constraints  A_eq @ x = b_eq   (T balance rows + 1 terminal row)
    A_eq = np.zeros((T + 1, 3 * T))
    b_eq = np.zeros(T + 1)
    for t in range(T):
        # s_t - s_{t-1} - ETA_C*DT*c_t + (DT/ETA_D)*d_t = 0
        A_eq[t, S + t] = 1.0
        A_eq[t, C + t] = -ETA_C * DT
        A_eq[t, D + t] = DT / ETA_D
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
# 4. A simple rule to beat  (YOUR TURN)
# ---------------------------------------------------------------------------
def naive_schedule(prices):
    """
    TODO (Alex): write a rule-of-thumb strategy that a trader with no optimiser
    might use, and return its profit for the day.

    Suggested rule: charge at full power in the k cheapest periods and
    discharge at full power in the k most expensive periods, where k is the
    number of periods needed to fill the battery from empty.

    Things you must decide (and justify in your write-up):
      - How do you pick k?  (Hint: E_MAX, P_MAX, DT and ETA_C are all involved.)
      - What if a cheap period comes AFTER an expensive one? Does the rule still
        respect 0 <= s_t <= E_MAX? If not, how do you handle it?
      - Do you count losses the same way the LP does?

    Return: profit in currency units (float).
    About 8-12 lines. np.argsort(prices) gives the indices from cheapest to dearest.
    """
    raise NotImplementedError


# ---------------------------------------------------------------------------
# 5. Run and report
# ---------------------------------------------------------------------------
def main():
    prices = load_prices(sys.argv[1]) if len(sys.argv) > 1 else SAMPLE_PRICES
    c, d, s, profit = optimise(prices)

    print(f"Battery: {P_MAX:.0f} MW / {E_MAX:.0f} MWh, round-trip efficiency {ETA_RT:.0%}")
    print(f"{'t':>3} {'price':>7} {'charge':>7} {'disch':>7} {'SoC':>7}")
    for t in range(len(prices)):
        print(f"{t:>3} {prices[t]:>7.1f} {c[t]:>7.1f} {d[t]:>7.1f} {s[t]:>7.1f}")
    print(f"\nOptimal profit for the day: {profit:,.0f}")
    print(f"Energy bought {c.sum()*DT:.1f} MWh, sold {d.sum()*DT:.1f} MWh")

    try:
        naive = naive_schedule(prices)
        print(f"Naive rule profit:          {naive:,.0f}  "
              f"(LP captures {profit / naive:.2f}x as much)")
    except NotImplementedError:
        print("Naive rule: not written yet (see naive_schedule).")

    try:
        import matplotlib.pyplot as plt
        hrs = np.arange(len(prices)) * DT
        fig, ax1 = plt.subplots(figsize=(9, 4))
        edges = np.arange(len(prices) + 1) * DT
        ax1.stairs(prices, edges, baseline=None, color="black", label="price")
        ax1.set_xlabel("hour"); ax1.set_ylabel("price per MWh")
        ax2 = ax1.twinx()
        ax2.bar(hrs, d - c, width=DT, align="edge", alpha=0.4, label="net discharge (MW)")
        ax2.plot(edges, np.concatenate([[SOC_0], s]), color="tab:green", label="state of charge (MWh)")
        ax2.set_ylabel("MW  /  MWh")
        fig.legend(loc="upper center", ncol=3, frameon=False)
        fig.subplots_adjust(top=0.85); fig.tight_layout(rect=(0, 0, 1, 0.9))
        fig.savefig("schedule.png", dpi=150)   # saved in the folder you run from
        print("Chart saved to schedule.png")
    except ImportError:
        pass


if __name__ == "__main__":
    main()
