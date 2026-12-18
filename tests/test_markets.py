"""Tests for src/markets.py on synthetic markets (no network)."""

import numpy as np
import pandas as pd
import pytest

import battery_lp as m
from data import ES_TZ, GB_TZ
from markets import DT_ES, Market, compare, eur_to_gbp, hourly_shape


def market(name: str, tz: str, dt: float, days: int = 7) -> Market:
    """A repeating hourly sample day on the market's grid, starting at local midnight."""
    per_hour = int(round(1 / dt))
    values = np.tile(np.repeat(m.SAMPLE_PRICES, per_hour), days)
    start = pd.Timestamp("2025-01-06", tz=tz).tz_convert("UTC")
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
    assert r["average_daily_spread"] == pytest.approx(m.SAMPLE_PRICES.max() - m.SAMPLE_PRICES.min())
    assert r["idle_days"] == 0 and r["monthly"].sum() == pytest.approx(r["lp_profit"])


def test_hourly_shape_is_in_local_time():
    shape = hourly_shape(market("Spain", ES_TZ, DT_ES))
    np.testing.assert_allclose(shape.to_numpy(), m.SAMPLE_PRICES)


def test_exchange_rate_comes_from_the_config():
    assert 0.5 < eur_to_gbp() < 1.5
