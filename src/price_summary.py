"""
Summary statistics for a year of GB half-hourly prices.

Run:  python src/price_summary.py            (2025, downloads once, then uses the cache)
      python src/price_summary.py 2024       (any other year)
"""

import sys

import pandas as pd

from battery import DEFAULT_BATTERY
from battery_lp import DEGRADATION_COST
from data import GB_TZ, by_day, fetch_prices
from forecast import TEST_YEAR


def daily_spread(prices: pd.Series, tz: str = GB_TZ) -> pd.Series:
    """Highest minus lowest price on each local calendar day (GB by default)."""
    daily = by_day(prices, tz)
    return daily.max() - daily.min()


def profitable_days(prices: pd.Series, eta_rt: float = DEFAULT_BATTERY.eta_rt,
                    deg_cost: float = DEGRADATION_COST) -> int:
    """
    Count days on which one buy-then-sell cycle makes money after wear.

    Buying 1 MWh at p_min and selling the eta_rt MWh that comes back at p_max
    earns eta_rt * p_max - p_min, less deg_cost on each of the eta_rt MWh
    discharged, so a day counts when eta_rt * (p_max - deg_cost) > p_min.
    Which price comes first does not matter: the battery starts half full
    (Battery.soc_0), so it can sell first and buy back later.
    The condition holds for negative prices too; a flat negative day counts,
    because being paid to take 1 MWh beats paying to dispose of eta_rt MWh.
    """
    daily = by_day(prices)
    return int((eta_rt * (daily.max() - deg_cost) > daily.min()).sum())


# ---------------------------------------------------------------------------
def main() -> None:
    """Print price statistics for one year (2025 unless given)."""
    year = int(sys.argv[1]) if len(sys.argv) > 1 else TEST_YEAR
    prices = fetch_prices(f"{year}-01-01", f"{year + 1}-01-01")

    missing = prices.isna().sum()
    print(f"\nGB Market Index price, {year}  (GBP/MWh, half-hourly, {len(prices)} periods)")
    print(f"  missing half-hours after cleaning: {missing}")
    print(f"  mean   {prices.mean():8.2f}")
    print(f"  std    {prices.std():8.2f}")
    print(f"  min    {prices.min():8.2f}   at {prices.idxmin():%Y-%m-%d %H:%M} UTC")
    print(f"  max    {prices.max():8.2f}   at {prices.idxmax():%Y-%m-%d %H:%M} UTC")
    print(f"  negative half-hours: {(prices < 0).sum()}")

    spread = daily_spread(prices)
    print(f"\nDaily spread (max - min) over {len(spread)} days")
    print(f"  mean {spread.mean():.2f}   median {spread.median():.2f}   "
          f"min {spread.min():.2f}   max {spread.max():.2f}")

    n_days = by_day(prices).ngroups
    for cost in (0.0, DEGRADATION_COST):
        n = profitable_days(prices, deg_cost=cost)
        print(f"Days profitable for a {DEFAULT_BATTERY.eta_rt:.0%} efficient battery, wear {cost:.0f} per MWh: "
              f"{n} of {n_days}")


if __name__ == "__main__":
    main()
