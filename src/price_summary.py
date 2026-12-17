"""
Summary statistics for a year of GB half-hourly prices.

Run:  python src/price_summary.py            (2025, downloads once, then uses the cache)
      python src/price_summary.py 2024       (any other year)
"""

import sys

import pandas as pd
from pandas.api.typing import SeriesGroupBy

from battery_lp import ETA_RT
from data import GB_TZ, fetch_prices


def by_day(prices: pd.Series) -> SeriesGroupBy:
    """Group half-hourly prices by GB calendar day (London time)."""
    local = prices.tz_convert(GB_TZ)
    return local.groupby(local.index.date)


def daily_spread(prices: pd.Series) -> pd.Series:
    """Highest minus lowest price on each GB calendar day."""
    daily = by_day(prices)
    return daily.max() - daily.min()


def profitable_days(prices: pd.Series, eta_rt: float = ETA_RT) -> int:
    """
    Count days on which one buy-then-sell cycle makes money.

    Buying 1 MWh at p_min and selling the eta_rt MWh that comes back at p_max
    earns eta_rt * p_max - p_min, so a day counts when p_max * eta_rt > p_min.
    Which price comes first does not matter: the battery starts half full
    (SOC_0 in battery_lp.py), so it can sell first and buy back later.
    The condition holds for negative prices too; a flat negative day counts,
    because being paid to take 1 MWh beats paying to dispose of eta_rt MWh.
    """
    daily = by_day(prices)
    return int((daily.max() * eta_rt > daily.min()).sum())


# ---------------------------------------------------------------------------
def main() -> None:
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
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

    n = profitable_days(prices)
    n_days = by_day(prices).ngroups
    print(f"Days profitable for a {ETA_RT:.0%} efficient battery: {n} of {n_days}")


if __name__ == "__main__":
    main()
