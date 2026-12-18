"""
Stage 9: revenue stacking. Day-ahead arbitrage plus GB Dynamic Containment (DC).

Run:  python src/stacking.py     (GB 2025; DC clearing prices from NESO, cached in data/)

Each half-hour the LP splits the battery's power between trading and reserved DC
availability (optimise_stacked() in battery_lp.py), keeping enough charge, and enough
empty room, to deliver the reserve. The year is run for both strategies (LP planned on
the regression forecast, and perfect foresight), settled at the real prices, and fed to
the same cash-flow model as arbitrage alone.

Reported:
1. Revenue by source (arbitrage, DC), NPV, IRR and break-even capex, against arbitrage
   alone and against a DC-only lower bound: full power reserved both ways in every
   block with no trading, which is feasible with the charge held at half (the
   headroom needs duration_h * P / eta_d MWh stored and duration_h * eta_c * P MWh
   free, 13 MWh each at 15 minutes and 50 MW).
2. Sensitivity of NPV to DC prices falling by 25 % and 50 % (the market is saturating).

If the state-of-charge headroom constraint (reserve_headroom(), TODO (Alex)) is not
written yet, the LP runs without it, and the output says so. That relaxation lets
reserve compete for power only. With perfect foresight its profit is then an upper
bound on the true stacked profit (a relaxed LP can only do better). With the forecast
it is not strictly a bound: a different plan is paid the real prices, so the realised
revenue can move either way, though in practice it will mostly fall. The DC-only case
is a true lower bound for both, since it needs neither headroom rows nor a forecast.

Writes results/stacking_2025.png and results/stacking_2025.csv.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from battery import DEFAULT_BATTERY
from battery_lp import DT_GB, RESERVE_DURATION_H, RESULTS, reserve_headroom, reserve_revenue
from finance import KW_PER_MW, FinanceAssumptions, capex, load_assumptions, returns
from forecast import TEST_YEAR
from sensitivity import STRATEGIES, Scenario, _trading, break_even_capex, reserve_history

DC_PRICE_FACTORS = (1.0, 0.75, 0.5)       # x 2025 DC clearing prices; 0.75 and 0.5 = falls of 25 and 50 %


def headroom_available() -> bool:
    """True once reserve_headroom() (TODO (Alex)) is written."""
    try:
        reserve_headroom(1, DEFAULT_BATTERY.soc_0, RESERVE_DURATION_H)
    except NotImplementedError:
        return False
    return True


def dc_only_revenue(factor: float = 1.0) -> float:
    """
    Lower bound on DC revenue: full power reserved for DC Low and DC High in every
    half-hour, no trading, paid the clearing prices x factor. Negative prices are
    declined (reserve 0), as the LP would.
    """
    dc = reserve_history()
    full = np.full(len(dc), DEFAULT_BATTERY.power_mw)
    return sum(reserve_revenue(np.clip(dc[side].to_numpy() * factor, 0.0, None), full, DT_GB)
               for side in ("low", "high"))


def fixed_revenue_break_even_capex(a: FinanceAssumptions, net_revenue: float) -> float:
    """
    Total capex per kW at which NPV = 0 for a revenue that does not depend on the
    schedule. NPV = PV(revenue) - s K for capex scale s, with K = -NPV at zero revenue
    (capex plus the PV of O&M and augmentation, all proportional to capex), so
    s* = 1 + NPV / K exactly: sensitivity.break_even_capex() finds the same by brentq.
    """
    scale = 1.0 + returns(a, net_revenue)["npv"] / -returns(a, 0.0)["npv"]
    return scale * capex(a) / (DEFAULT_BATTERY.power_mw * KW_PER_MW)


def case_table(headroom: bool) -> pd.DataFrame:
    """One row per (strategy, DC price factor) plus arbitrage alone and DC alone."""
    a = load_assumptions()
    rows = []
    for strategy in STRATEGIES:
        for factor in (0.0, *DC_PRICE_FACTORS):
            scenario = Scenario(strategy=strategy, reserve_factor=factor, headroom=headroom)
            trading = _trading(scenario)
            r = returns(a, trading.net_revenue)
            rows.append({"strategy": strategy, "dc_price_factor": factor,
                         "case": "arbitrage only" if factor == 0 else "stacked",
                         "arbitrage_revenue": trading.arbitrage_revenue,
                         "dc_revenue": trading.reserve_revenue, "net_revenue": trading.net_revenue,
                         "npv": r["npv"], "irr": r["irr"], "payback_years": r["payback_years"],
                         "break_even_capex": break_even_capex(a, scenario)})
    for factor in DC_PRICE_FACTORS:
        revenue = dc_only_revenue(factor)
        r = returns(a, revenue)
        rows.append({"strategy": "no trading", "dc_price_factor": factor, "case": "DC only (lower bound)",
                     "arbitrage_revenue": 0.0, "dc_revenue": revenue, "net_revenue": revenue,
                     "npv": r["npv"], "irr": r["irr"], "payback_years": r["payback_years"],
                     "break_even_capex": fixed_revenue_break_even_capex(a, revenue)})
    return pd.DataFrame(rows)


def plot_revenue(table: pd.DataFrame, label: str, path: Path) -> None:
    """Annual revenue by source for each case, with NPV written above each bar."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = table.reset_index(drop=True)
    names = [f"{r['strategy']}\n{r['case']}" + ("" if r["dc_price_factor"] == 0 else
                                                f"\nDC x{r['dc_price_factor']:.2f}")
             for _, r in rows.iterrows()]
    x = np.arange(len(rows))
    fig, ax = plt.subplots(figsize=(12, 4.8))
    ax.bar(x, rows["arbitrage_revenue"] / 1e6, label="day-ahead arbitrage")
    ax.bar(x, rows["dc_revenue"] / 1e6, bottom=rows["arbitrage_revenue"] / 1e6,
           label="Dynamic Containment availability")
    for i, r in rows.iterrows():
        ax.text(i, r["net_revenue"] / 1e6, f"NPV {r['npv'] / 1e6:+.1f}m", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x, names, fontsize=6)
    ax.set_ylabel("annual revenue (GBP million, real)")
    ax.set_title(f"GB {TEST_YEAR}, 50 MW / 100 MWh: revenue by source ({label})", fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


def main() -> None:
    """Run the stacked year, print revenue by source and the investment case; save chart and CSV."""
    headroom = headroom_available()
    label = "state-of-charge headroom enforced" if headroom else \
        "PROVISIONAL: headroom not enforced, stacked figures are upper bounds"
    if not headroom:
        print("\n" + "!" * 88 + "\n  reserve_headroom() in battery_lp.py is a TODO (Alex): the LP runs WITHOUT the "
              "state-of-\n  charge headroom. Stacked figures are upper bounds (strictly so for perfect "
              "foresight);\n  the DC-only rows are true lower bounds.\n" + "!" * 88)
    a = load_assumptions()
    dc = reserve_history()
    print(f"\nGB {TEST_YEAR}, {DEFAULT_BATTERY.power_mw:.0f} MW / {DEFAULT_BATTERY.energy_mwh:.0f} MWh, "
          f"capex {capex(a) / 1e6:.1f}m GBP; DC mean clearing price: Low {dc['low'].mean():.2f}, "
          f"High {dc['high'].mean():.2f} GBP/MW/h ({label})")
    table = case_table(headroom)
    print(f"  {'strategy':<18} {'case':<22} {'DC x':>5} {'arbitrage':>11} {'DC':>11} {'total':>11} "
          f"{'NPV':>12} {'IRR':>7} {'payback':>8} {'BE capex':>9}")
    for _, r in table.iterrows():
        payback = "never" if np.isnan(r["payback_years"]) else f"{r['payback_years']:.1f}y"
        irr = "n/a" if np.isnan(r["irr"]) else f"{r['irr']:.1%}"
        print(f"  {r['strategy']:<18} {r['case']:<22} {r['dc_price_factor']:>5.2f} "
              f"{r['arbitrage_revenue']:>11,.0f} {r['dc_revenue']:>11,.0f} {r['net_revenue']:>11,.0f} "
              f"{r['npv']:>12,.0f} {irr:>7} {payback:>8} {r['break_even_capex']:>9.0f}")
    print("  (BE capex: total capex in GBP/kW at which NPV = 0)")
    plot_revenue(table, label, RESULTS / f"stacking_{TEST_YEAR}.png")
    csv = RESULTS / f"stacking_{TEST_YEAR}.csv"
    table.assign(headroom=headroom).to_csv(csv, index=False, float_format="%.2f")
    print(f"Results saved to {csv}")


if __name__ == "__main__":
    main()
