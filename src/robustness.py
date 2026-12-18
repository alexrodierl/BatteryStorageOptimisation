"""
Stage 10: does the investment case survive a different price level or another year?

Run:  python src/robustness.py     (GB 2024 and 2025)

1. Price-level Monte Carlo. The Stage 5 Monte Carlo resamples forecast errors around
2025's prices, so every simulated year has 2025's price level. Here each simulated
year instead takes a whole year of history: a window of LEVEL_WINDOW_DAYS consecutive
days from 2024 to 2025. Its level factors are

    L_spread = mean daily spread (max - min) in the window / mean daily spread in 2025
    L_dc     = mean DC price (Low + High) in the window   / mean DC price in 2025,

drawn together from the same window, so a year of wide spreads keeps the DC prices
that went with it. The year's revenue is the LP's 2025 revenue with every daily
spread scaled by L_spread (sensitivity.scale_volatility, which keeps each day's mean)
and, when stacking, DC prices scaled by L_dc. The LP is re-run (forecast refitted,
schedule re-planned) at LEVEL_GRID_POINTS levels across the range seen and
interpolated linearly between them. Revenue paths are built as in finance.py: each
year an independent window, or one window for the whole life.

Two years of history limit this: no window can be more extreme than 2024 or 2025.

2. Another year. Every case (arbitrage only and stacked, perfect foresight and the
   forecast fitted on the year before) is run on 2024 as well as 2025, each with its
   own prices, DC prices and daily shapes, with NPV, IRR, break-even capex and the
   break-even average daily spread (sensitivity.break_even_volatility times the
   year's own mean spread).

Writes results/level_npv_2025.png and results/years.csv.
"""

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from battery_lp import RESULTS
from data import GB_TZ, fetch_dc_prices
from finance import (NPV_PATHS, FinanceAssumptions, evaluate, load_assumptions, npv_distribution,
                     plot_npv_histogram)
from forecast import TEST_YEAR, TRAIN_YEAR, local_dates, year
from price_summary import daily_spread
from sensitivity import (STRATEGIES, Scenario, _revenue, _trading, break_even_capex, break_even_volatility,
                         price_history)

LEVEL_WINDOW_DAYS = 365      # days in one historical "year" of prices
LEVEL_GRID_POINTS = 3        # LP re-runs per level axis; revenue is close to linear in the levels
CASES = {"arbitrage only": 0.0, "arbitrage + DC": 1.0}   # reserve_factor at L_dc = 1
YEARS = (2024, 2025)         # traded years compared; each forecast is fitted on the year before


def daily_dc_price(reserve: pd.DataFrame, tz: str = GB_TZ) -> pd.Series:
    """Mean of DC Low + DC High (GBP per MW per hour) on each local day."""
    total = reserve["low"] + reserve["high"]
    return total.groupby(local_dates(total.index, tz)).mean()


def level_factors(spread: pd.Series, dc: pd.Series, base_year: int,
                  window_days: int = LEVEL_WINDOW_DAYS) -> pd.DataFrame:
    """
    One row per window of window_days consecutive days: its mean daily spread and mean
    daily DC price, each divided by the base_year mean. Both inputs are daily series
    indexed by date; the windows are those both series cover in full.
    """
    days = pd.DataFrame({name: s.set_axis(pd.DatetimeIndex(s.index))
                         for name, s in (("spread", spread), ("dc", dc))})
    if days.isna().any().any():
        raise ValueError("level_factors needs a spread and a DC price on every day")
    base = days[days.index.year == base_year].mean()
    windows = days.rolling(window_days).mean().dropna()
    if windows.empty:
        raise ValueError(f"fewer than {window_days} days of history")
    return windows / base


def level_history(test_year: int = TEST_YEAR) -> pd.DataFrame:
    """Level factors from TRAIN_YEAR to test_year, relative to test_year (see level_factors)."""
    prices = price_history()
    dc = fetch_dc_prices(f"{TRAIN_YEAR}-01-01", f"{test_year + 1}-01-01")
    return level_factors(daily_spread(prices), daily_dc_price(dc), test_year)


def revenue_at_levels(levels: pd.DataFrame, strategy: str, reserve_factor: float,
                      points: int = LEVEL_GRID_POINTS) -> np.ndarray:
    """
    Annual net revenue (GBP) at each row's level factors: the LP re-run on a grid of
    `points` spread levels (and DC levels when reserve_factor > 0) spanning the rows,
    interpolated linearly.
    """
    spread_grid = np.linspace(levels["spread"].min(), levels["spread"].max(), points)
    if reserve_factor == 0:
        revenue = [_revenue(Scenario(volatility=f, strategy=strategy)) for f in spread_grid]
        return np.interp(levels["spread"], spread_grid, revenue)
    dc_grid = np.linspace(levels["dc"].min(), levels["dc"].max(), points)
    revenue = [[_revenue(Scenario(volatility=f, strategy=strategy, reserve_factor=reserve_factor * g))
                for g in dc_grid] for f in spread_grid]
    surface = RegularGridInterpolator((spread_grid, dc_grid), np.array(revenue))
    return surface(levels[["spread", "dc"]].to_numpy())


def year_table(a: FinanceAssumptions, years: tuple[int, ...] = YEARS) -> pd.DataFrame:
    """
    One row per year, case and strategy: net revenue, NPV, IRR, payback, break-even
    capex (GBP/kW) and break-even average daily spread (GBP/MWh; NaN if NPV does not
    change sign inside sensitivity.VOLATILITY_SEARCH).
    """
    rows = []
    for y in years:
        spread = daily_spread(year(price_history(y), y)).mean()
        for case, factor in CASES.items():
            for strategy in STRATEGIES:
                s = Scenario(strategy=strategy, reserve_factor=factor, year=y)
                trading = _trading(s)
                r = evaluate(a, trading)
                rows.append({"year": y, "case": case, "strategy": strategy, "average_daily_spread": spread,
                             "arbitrage_revenue": trading.arbitrage_revenue,
                             "reserve_revenue": trading.reserve_revenue, "net_revenue": trading.net_revenue,
                             "npv": r["npv"], "irr": r["irr"], "payback_years": r["payback_years"],
                             "break_even_capex": break_even_capex(a, s),
                             "break_even_spread": break_even_volatility(a, s) * spread})
    return pd.DataFrame(rows)


def main() -> None:
    """Year comparison, then P(NPV > 0) under price-level risk; print and save."""
    a = load_assumptions()
    table = year_table(a)
    print("\nGB, each year traded on its own prices (forecast fitted on the year before)")
    print(f"  {'year':<5} {'case':<16} {'strategy':<18} {'spread':>7} {'net revenue':>12} {'NPV':>12} "
          f"{'IRR':>6} {'payback':>8} {'BE capex':>9} {'BE spread':>10}")
    for _, r in table.iterrows():
        payback = "never" if np.isnan(r["payback_years"]) else f"{r['payback_years']:.1f}y"
        print(f"  {r['year']:<5} {r['case']:<16} {r['strategy']:<18} {r['average_daily_spread']:>7.1f} "
              f"{r['net_revenue']:>12,.0f} {r['npv']:>12,.0f} {r['irr']:>6.1%} {payback:>8} "
              f"{r['break_even_capex']:>9.0f} {r['break_even_spread']:>10.1f}")
    print("  (spread and BE spread: average daily max - min, GBP/MWh; BE capex: GBP/kW at NPV = 0)")
    csv = RESULTS / "years.csv"
    table.to_csv(csv, index=False, float_format="%.2f")
    print(f"Results saved to {csv}")

    levels = level_history()
    print(f"\nPrice levels in {len(levels)} windows of {LEVEL_WINDOW_DAYS} days, "
          f"{TRAIN_YEAR} to {TEST_YEAR}, relative to {TEST_YEAR}:")
    for name, values in levels.items():
        print(f"  {name:<7} min {values.min():.3f}   mean {values.mean():.3f}   max {values.max():.3f}")

    print(f"\nNPV over {NPV_PATHS:,} revenue paths, GB {TEST_YEAR} trading at those price levels")
    print(f"  {'case':<16} {'strategy':<18} {'revenue paths':<18} {'mean NPV':>12} {'P5':>12} "
          f"{'P95':>12} {'P(NPV > 0)':>11}")
    shown = {}
    for case, factor in CASES.items():
        for strategy in STRATEGIES:
            revenue = revenue_at_levels(levels, strategy, factor)
            for persistent, label in ((False, "independent years"), (True, "one level for life")):
                values = npv_distribution(a, revenue, persistent=persistent)
                lo, hi = np.percentile(values, (5, 95))
                print(f"  {case:<16} {strategy:<18} {label:<18} {values.mean():>12,.0f} {lo:>12,.0f} "
                      f"{hi:>12,.0f} {np.mean(values > 0):>10.1%}")
                if strategy == "forecast" and persistent:
                    shown[case] = values
    plot_npv_histogram(shown, f"GB {TEST_YEAR} trading on the forecast at {TRAIN_YEAR}-{TEST_YEAR} "
                       "price levels (one level for life): NPV distribution",
                       RESULTS / f"level_npv_{TEST_YEAR}.png")


if __name__ == "__main__":
    main()
