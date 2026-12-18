"""
Backtest a year: the LP and the naive rule on every GB day, carrying state of charge.

Run:  python src/backtest.py          (2025)
      python src/backtest.py 2024     (any year with prices in the cache or on Elexon)

Writes results/backtest_<year>.csv (daily results at DEGRADATION_COST) and two charts:
monthly profit, and annual profit against the degradation cost.

Design notes
------------
* Each day is optimised knowing only that day's prices (day-ahead: tomorrow's
  auction has not cleared when today's schedule is committed).
* The day starts with the charge the previous day left and may end anywhere
  (soc_end=None), so energy bought late one day can be sold the next morning.
  Summing daily profits is then exact cash accounting.
* The year starts empty (SOC_START = 0), so every MWh sold was bought within the
  year. Charge left at the end of the year is not valued (at most E_MAX MWh).
* A day with missing prices is skipped: the battery idles, its charge is carried
  unchanged, and the day is flagged in the CSV and the printed summary.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from battery_lp import DEGRADATION_COST, DT_GB, E_MAX, ETA_D, RESULTS, naive_schedule, optimise
from data import by_day, fetch_prices
from price_summary import profitable_days

SOC_START = 0.0                            # MWh at 00:00 on 1 January
DEG_COST_SWEEP = (0.0, 5.0, 10.0, 20.0)    # GBP per MWh discharged
SIMULTANEOUS_TOL = 1e-3                    # MW: c and d both above this counts as simultaneous


def run_backtest(prices: pd.Series, deg_cost: float = DEGRADATION_COST, dt: float = DT_GB,
                 soc_start: float = SOC_START) -> pd.DataFrame:
    """
    One row per GB calendar day, indexed by date:
        periods, missing_periods
        lp_profit, naive_profit                     GBP, after degradation
        lp_discharged_mwh, naive_discharged_mwh     energy sold to the grid
        lp_soc_end, naive_soc_end                   MWh carried into the next day
        lp_simultaneous_periods                     periods with c > 0 and d > 0 at once
    """
    rows = []
    soc = {"lp": soc_start, "naive": soc_start}
    for date, day in by_day(prices):
        p = day.to_numpy(dtype=float)
        row = {"date": date, "periods": len(p), "missing_periods": int(np.isnan(p).sum())}
        if row["missing_periods"]:
            for name in soc:                       # idle: no trades, charge carried unchanged
                row |= {f"{name}_profit": 0.0, f"{name}_discharged_mwh": 0.0,
                        f"{name}_soc_end": soc[name]}
            row["lp_simultaneous_periods"] = 0
            rows.append(row)
            continue

        schedules = {
            "lp": optimise(p, dt, deg_cost, soc_start=soc["lp"], soc_end=None),
            "naive": naive_schedule(p, dt, deg_cost, soc_start=soc["naive"]),
        }
        for name, (c, d, s, profit) in schedules.items():
            soc[name] = s[-1]
            row |= {f"{name}_profit": profit, f"{name}_discharged_mwh": float(d.sum() * dt),
                    f"{name}_soc_end": s[-1]}
        c, d = schedules["lp"][:2]
        row["lp_simultaneous_periods"] = int(np.sum(np.minimum(c, d) > SIMULTANEOUS_TOL))
        rows.append(row)

    out = pd.DataFrame(rows)
    out["date"] = pd.to_datetime(out["date"])
    return out.set_index("date")


def uplift_pct(lp: float, naive: float) -> float:
    """How much more the LP earns than the rule, as a percentage of the rule's profit."""
    return 100.0 * (lp - naive) / naive


def equivalent_cycles(discharged_mwh: float) -> float:
    """Full cycles: energy drawn from the store (discharged / ETA_D) over its capacity."""
    return discharged_mwh / ETA_D / E_MAX


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def plot_monthly(daily: pd.DataFrame, title: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    monthly = daily[["lp_profit", "naive_profit"]].groupby(daily.index.month).sum() / 1e3
    x = np.arange(len(monthly))
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar(x - 0.2, monthly["lp_profit"], width=0.4, label="LP (perfect foresight within each day)")
    ax.bar(x + 0.2, monthly["naive_profit"], width=0.4, label="naive rule")
    ax.set_xticks(x, [pd.Timestamp(2000, m, 1).strftime("%b") for m in monthly.index])
    ax.set_ylabel("profit (GBP thousand)")
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    _save(fig, path)


def plot_degradation_sweep(totals: pd.DataFrame, title: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(totals.index, totals["lp"] / 1e3, marker="o", label="LP")
    ax.plot(totals.index, totals["naive"] / 1e3, marker="o", label="naive rule")
    ax.set_xticks(totals.index)
    ax.set_xlabel("degradation cost (GBP per MWh discharged)")
    ax.set_ylabel("annual profit (GBP thousand)")
    ax.set_ylim(bottom=0)
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    _save(fig, path)


def _save(fig, path: Path) -> None:
    import matplotlib.pyplot as plt

    fig.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


# ---------------------------------------------------------------------------
def main() -> None:
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
    prices = fetch_prices(f"{year}-01-01", f"{year + 1}-01-01")

    costs = sorted(set(DEG_COST_SWEEP) | {DEGRADATION_COST})
    runs = {k: run_backtest(prices, k) for k in costs}
    daily = runs[DEGRADATION_COST]

    csv_path = RESULTS / f"backtest_{year}.csv"
    daily.to_csv(csv_path, float_format="%.2f")
    print(f"\nDaily results saved to {csv_path}")

    lp, naive = daily["lp_profit"].sum(), daily["naive_profit"].sum()
    print(f"\nGB {year}, degradation {DEGRADATION_COST:.0f} GBP per MWh discharged")
    print(f"  LP annual profit     {lp:>12,.0f}   "
          f"({equivalent_cycles(daily['lp_discharged_mwh'].sum()):.0f} equivalent full cycles)")
    print(f"  naive annual profit  {naive:>12,.0f}   "
          f"({equivalent_cycles(daily['naive_discharged_mwh'].sum()):.0f} equivalent full cycles)")
    print(f"  LP uplift over naive {uplift_pct(lp, naive):>11.1f} %")

    skipped = daily.index[daily["missing_periods"] > 0]
    if len(skipped):
        print(f"  skipped (missing prices, battery idle): {', '.join(f'{d:%Y-%m-%d}' for d in skipped)}")
    simultaneous = daily.loc[daily["lp_simultaneous_periods"] > 0, "lp_simultaneous_periods"]
    print(f"  LP periods charging and discharging at once: {simultaneous.sum()}"
          + "".join(f"\n    {d:%Y-%m-%d}: {n}" for d, n in simultaneous.items()))

    totals = pd.DataFrame({k: {"lp": r["lp_profit"].sum(), "naive": r["naive_profit"].sum(),
                               "simultaneous": r["lp_simultaneous_periods"].sum()}
                           for k, r in runs.items()}).T
    print("\nAnnual profit against degradation cost")
    print(f"  {'cost':>5} {'LP':>12} {'naive':>12} {'uplift':>8} {'simult.':>8} {'profitable days':>16}")
    for k, t in totals.iterrows():
        print(f"  {k:>5.0f} {t['lp']:>12,.0f} {t['naive']:>12,.0f} "
              f"{uplift_pct(t['lp'], t['naive']):>7.1f}% {t['simultaneous']:>8.0f} "
              f"{profitable_days(prices, deg_cost=k):>12} of {by_day(prices).ngroups}")

    plot_monthly(daily, f"GB {year}: monthly profit, degradation {DEGRADATION_COST:.0f} GBP/MWh",
                 RESULTS / f"backtest_{year}_monthly.png")
    plot_degradation_sweep(totals, f"GB {year}: annual profit against degradation cost",
                           RESULTS / f"backtest_{year}_degradation.png")


if __name__ == "__main__":
    main()
