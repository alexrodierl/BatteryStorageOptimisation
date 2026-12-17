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


# ---------------------------------------------------------------------------
# YOUR TURN
# ---------------------------------------------------------------------------
def daily_spread(prices: pd.Series) -> pd.Series:
    """
    TODO (Alex): return a pandas Series, one value per day: max price minus min price.

    Hint: by_day(prices) gives you a GroupBy object. GroupBy has .max() and .min(),
    and subtracting two Series lines them up by date automatically. 1-3 lines.
    """
    raise NotImplementedError


def profitable_days(prices: pd.Series, eta_rt: float = ETA_RT) -> int:
    """
    TODO (Alex): return how many days have a spread big enough for a battery
    with round-trip efficiency eta_rt to make money from one buy-then-sell cycle.

    Hint: this is the Stage 2 exercise in docs/PLAN.md. Buying 1 MWh at p_buy
    and selling what comes back out at p_sell is profitable when
        p_sell * eta_rt > p_buy.
    So for each day, compare the daily max (times eta_rt) with the daily min.

    Think about, and note in your write-up:
      - The test uses max and min, but ignores WHICH comes first in the day.
        Does that matter here? (Look at SOC_0 in battery_lp.py: the battery
        starts half full, so it can sell first and buy back later.)
      - Why is "max - min > 0" the wrong test? What spread does a 90 %
        battery actually need when prices are around 80 GBP/MWh?
      - Negative prices happen in GB. Does your condition still make sense
        when p_buy < 0?
    3-5 lines.
    """
    raise NotImplementedError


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

    try:
        spread = daily_spread(prices)
        print(f"\nDaily spread (max - min) over {len(spread)} days")
        print(f"  mean {spread.mean():.2f}   median {spread.median():.2f}   "
              f"min {spread.min():.2f}   max {spread.max():.2f}")
    except NotImplementedError:
        print("\nDaily spread: not written yet (see daily_spread).")

    try:
        n = profitable_days(prices)
        n_days = by_day(prices).ngroups
        print(f"Days profitable for a {ETA_RT:.0%} efficient battery: {n} of {n_days}")
    except NotImplementedError:
        print("Profitable days: not written yet (see profitable_days).")


if __name__ == "__main__":
    main()
