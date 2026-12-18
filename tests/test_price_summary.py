"""Tests for the daily statistics in src/price_summary.py. No network needed."""

import pandas as pd
import pytest

from price_summary import daily_spread, profitable_days

PERIODS_PER_DAY = 48   # January: London time equals UTC, so no clock change


def days(*daily_prices: list[float]) -> pd.Series:
    """Half-hourly UTC prices: each argument is one day, repeated to fill 48 periods."""
    values = []
    for day in daily_prices:
        values += (day * PERIODS_PER_DAY)[:PERIODS_PER_DAY]
    index = pd.date_range("2025-01-01", periods=len(values), freq="30min", tz="UTC")
    return pd.Series(values, index=index)


def test_daily_spread_is_max_minus_min_per_day():
    spread = daily_spread(days([40.0, 100.0], [50.0, 50.0], [-30.0, 20.0]))
    assert list(spread) == [60.0, 0.0, 50.0]


def test_daily_spread_groups_by_london_day():
    # 23:30 UTC on 30 June is 00:30 on 1 July in London (BST), so it joins 1 July.
    index = pd.to_datetime(["2025-06-30 22:30", "2025-06-30 23:30", "2025-07-01 10:00"], utc=True)
    spread = daily_spread(pd.Series([10.0, 90.0, 30.0], index=index))
    assert list(spread) == [0.0, 60.0]


@pytest.mark.parametrize("day, profitable", [
    ([50.0], False),            # flat positive: losses make every cycle lose money
    ([50.0, 55.0], False),      # 55 * 0.9 = 49.5 < 50
    ([50.0, 60.0], True),       # 60 * 0.9 = 54 > 50
    ([-20.0, 10.0], True),      # paid to charge
    ([-10.0], True),            # flat negative: -10 * 0.9 = -9 > -10
    ([-10.0, -9.5], True),      # all negative, still pays
])
def test_profitable_day_condition_without_wear(day, profitable):
    assert profitable_days(days(day), deg_cost=0.0) == int(profitable)


@pytest.mark.parametrize("day, profitable", [
    ([50.0, 60.0], False),      # 0.9 * (60 - 10) = 45 < 50: wear removes the margin
    ([50.0, 70.0], True),       # 0.9 * (70 - 10) = 54 > 50
    ([-10.0], False),           # 0.9 * (-10 - 10) = -18 < -10: burning no longer pays
    ([-20.0, 10.0], True),      # 0.9 * (10 - 10) = 0 > -20
])
def test_profitable_day_condition_with_wear(day, profitable):
    assert profitable_days(days(day), deg_cost=10.0) == int(profitable)


def test_profitable_days_counts_only_qualifying_days():
    days_ = days([40.0, 100.0], [50.0], [50.0, 55.0], [-5.0, 0.0])
    assert profitable_days(days_, deg_cost=0.0) == 2


def test_profitable_days_depends_on_efficiency():
    prices = days([50.0, 55.0])
    assert profitable_days(prices, eta_rt=0.90, deg_cost=0.0) == 0
    assert profitable_days(prices, eta_rt=0.95, deg_cost=0.0) == 1   # 55 * 0.95 = 52.25 > 50
