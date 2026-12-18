"""Tests for src/robustness.py: level factors and revenue at those levels."""

import numpy as np
import pandas as pd
import pytest

import robustness
from robustness import daily_dc_price, level_factors, revenue_at_levels


def daily(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="D").date)


def test_level_factors_are_window_means_over_the_base_year_mean():
    # 2024: spread 50, DC 2; 2025: spread 100, DC 4. Window = one year of days.
    n24, n25 = 366, 365
    spread = daily([50.0] * n24 + [100.0] * n25)
    dc = daily([2.0] * n24 + [4.0] * n25)
    levels = level_factors(spread, dc, base_year=2025, window_days=365)
    assert len(levels) == n24 + n25 - 365 + 1
    assert levels.iloc[0].tolist() == pytest.approx([0.5, 0.5])     # all of 2024
    assert levels.iloc[-1].tolist() == pytest.approx([1.0, 1.0])    # all of 2025
    middle = levels.iloc[183]                     # days 183 to 547: 183 of 2024, 182 of 2025
    assert middle["spread"] == pytest.approx((183 * 50 + 182 * 100) / 365 / 100)


def test_level_factors_refuse_gaps_and_short_history():
    spread, dc = daily([1.0] * 10), daily([1.0] * 10)
    with pytest.raises(ValueError, match="fewer than"):
        level_factors(spread, dc, base_year=2024, window_days=365)
    with pytest.raises(ValueError, match="every day"):
        level_factors(spread, dc.iloc[1:], base_year=2024, window_days=5)


def test_daily_dc_price_is_mean_of_low_plus_high_by_gb_day():
    index = pd.date_range("2025-06-30 23:00", periods=4, freq="30min", tz="UTC")   # 00:00 BST on 1 July
    reserve = pd.DataFrame({"low": [1.0, 2.0, 3.0, 4.0], "high": [1.0, 1.0, 1.0, 1.0]}, index=index)
    out = daily_dc_price(reserve)
    assert out.tolist() == [3.5] and out.index[0] == np.datetime64("2025-07-01")


def test_revenue_is_interpolated_between_lp_runs(monkeypatch):
    # A revenue linear in both levels is reproduced exactly by the linear interpolation.
    def fake(scenario):
        return 1e6 * scenario.volatility + 2e6 * scenario.reserve_factor
    monkeypatch.setattr(robustness, "_revenue", fake)
    levels = pd.DataFrame({"spread": [0.8, 0.9, 1.1], "dc": [0.5, 1.0, 0.7]})
    np.testing.assert_allclose(revenue_at_levels(levels, "forecast", 0.0), 1e6 * levels["spread"])
    np.testing.assert_allclose(revenue_at_levels(levels, "forecast", 1.0),
                               1e6 * levels["spread"] + 2e6 * levels["dc"])
