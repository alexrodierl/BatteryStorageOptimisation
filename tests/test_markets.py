"""Tests for src/markets.py on synthetic markets (no network)."""

import numpy as np
import pandas as pd
import pytest

import optimiser as m
from battery_lp import SAMPLE_PRICES
from data import ES_TZ, GB_TZ
from markets import DT_ES, Market, compare, eur_to_gbp, hourly_shape


def market(name: str, tz: str, dt: float, days: int = 28) -> Market:
    """
    A repeating hourly sample day on the market's grid, starting at local midnight on
    16 December 2024: 16 days of TRAIN_YEAR to fit the forecast, then 12 days of 2025.
    """
    per_hour = int(round(1 / dt))
    values = np.tile(np.repeat(SAMPLE_PRICES, per_hour), days)
    start = pd.Timestamp("2024-12-16", tz=tz).tz_convert("UTC")
    index = pd.date_range(start, periods=len(values), freq=f"{int(dt * 60)}min")
    return Market(name, pd.Series(values, index=index), dt, tz)


def test_same_prices_on_any_grid_earn_the_same():
    # The hourly day written as half-hours (GB) or quarter-hours (Spain) is the same day,
    # so the LP earns the same. The naive rule does not: it trades its n cheapest and
    # dearest *periods*, and finer periods let it stop closer to full or empty.
    gb = compare(market("GB", GB_TZ, m.DT_GB))
    es = compare(market("Spain", ES_TZ, DT_ES))
    assert es["naive_profit"] != pytest.approx(gb["naive_profit"], rel=1e-6)
    for key in ("lp_profit", "net_revenue", "average_daily_spread", "mean_price"):
        assert es[key] == pytest.approx(gb[key], rel=1e-6), key


def test_compare_reports_a_consistent_year():
    r = compare(market("Spain", ES_TZ, DT_ES))
    assert r["lp_profit"] >= r["naive_profit"] > 0
    assert r["average_daily_spread"] == pytest.approx(SAMPLE_PRICES.max() - SAMPLE_PRICES.min())
    assert r["idle_days"] == 0 and r["monthly"].sum() == pytest.approx(r["lp_profit"])


@pytest.mark.parametrize("tz, dt", [(GB_TZ, m.DT_GB), (ES_TZ, DT_ES)])
def test_forecast_of_a_repeating_day_is_perfect_on_any_grid(tz, dt):
    # Every day is the same, so yesterday's price is today's: the regression fitted on
    # TRAIN_YEAR forecasts each test day exactly, on half-hours or quarter-hours alike,
    # and the forecast strategy earns what perfect foresight earns.
    r = compare(market("X", tz, dt))
    assert r["forecast_mae"] == pytest.approx(0.0, abs=1e-6)
    assert r["lp_profit_forecast"] == pytest.approx(r["lp_profit"], rel=1e-6)
    assert r["npv_forecast"] == pytest.approx(r["npv"], rel=1e-6)


def test_market_trades_only_the_test_year():
    mk = market("Spain", ES_TZ, DT_ES)
    days = mk.prices.tz_convert(ES_TZ).index.year
    assert set(days) == {2025} and len(mk.history) > len(mk.prices)


def test_hourly_shape_is_in_local_time():
    shape = hourly_shape(market("Spain", ES_TZ, DT_ES))
    np.testing.assert_allclose(shape.to_numpy(), SAMPLE_PRICES)


def test_exchange_rate_comes_from_the_config():
    assert 0.5 < eur_to_gbp() < 1.5
