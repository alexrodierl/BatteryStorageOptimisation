"""Tests for src/sensitivity.py. Revenue is stubbed where the test is about the finance."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

import sensitivity as sens
from battery import DEFAULT_BATTERY
from finance import cash_flows, load_assumptions, npv
from forecast import local_dates
from price_summary import daily_spread


def two_days() -> pd.Series:
    index = pd.date_range("2025-01-01", periods=96, freq="30min", tz="UTC")
    return pd.Series(np.r_[np.linspace(20, 120, 48), np.linspace(60, 70, 48)], index=index)


@pytest.mark.parametrize("factor", [0.0, 0.5, 1.0, 2.0])
def test_scaling_volatility_keeps_daily_means_and_scales_spreads(factor):
    p = two_days()
    q = sens.scale_volatility(p, factor)
    days = local_dates(p.index)
    np.testing.assert_allclose(q.groupby(days).mean(), p.groupby(days).mean())
    np.testing.assert_allclose(daily_spread(q), factor * daily_spread(p))


@pytest.fixture
def stub_revenue(monkeypatch):
    """Revenue proportional to the spread factor; capacity and wear ignored."""
    def revenue(scenario):
        return 2_000_000.0 * scenario.volatility
    monkeypatch.setattr(sens, "_revenue", revenue)


def test_break_even_capex_makes_npv_zero(stub_revenue):
    a = load_assumptions()
    per_kw = sens.break_even_capex(a)
    scale = per_kw / (sens.capex(a) / (DEFAULT_BATTERY.power_mw * 1000.0))
    scaled = replace(a, capex_energy=a.capex_energy * scale, capex_power=a.capex_power * scale)
    assert npv(a.discount_rate, cash_flows(scaled, 2_000_000.0)) == pytest.approx(0.0, abs=1.0)


def test_break_even_volatility_solves_npv(stub_revenue):
    a = load_assumptions()
    f = sens.break_even_volatility(a)
    assert sens.project_npv(a, sens.Scenario(volatility=f)) == pytest.approx(0.0, abs=50_000)
    assert 1.0 < f < 6.0


def test_break_even_volatility_is_nan_when_already_profitable(stub_revenue):
    cheap = replace(load_assumptions(), capex_energy=1.0, capex_power=1.0)
    assert np.isnan(sens.break_even_volatility(cheap))


def test_tornado_rows_are_sorted_by_swing(stub_revenue):
    table = sens.tornado(load_assumptions())
    assert list(table["swing"]) == sorted(table["swing"], reverse=True)
    assert set(table["input"]) == {"capex", "discount rate", "round-trip efficiency", "LP wear charge",
                                   "duration", "price volatility"}
    capex_row = table.set_index("input").loc["capex"]
    assert capex_row["npv_low"] > capex_row["npv_high"]          # cheaper battery, higher NPV


def test_flat_days_earn_nothing():
    # Volatility 0 makes every day flat, so with any wear charge the LP never trades.
    index = pd.date_range("2024-01-01", "2026-01-01", freq="30min", tz="UTC", inclusive="left")
    hours = index.hour + index.minute / 60
    history = pd.Series(70 + 30 * np.sin(2 * np.pi * hours / 24), index=index)
    flat = sens.Scenario(volatility=0.0, strategy="perfect foresight")
    assert sens.annual_net_revenue(flat, history) == pytest.approx(0.0, abs=1e-6)


def test_unknown_strategy_is_refused():
    with pytest.raises(ValueError, match="unknown strategy"):
        sens.annual_net_revenue(sens.Scenario(strategy="clairvoyant"), two_days())


def test_reserve_plan_is_yesterdays_price_for_the_forecast():
    index = pd.date_range("2025-01-01", periods=96, freq="30min", tz="UTC")
    dc = pd.DataFrame({"low": np.r_[np.full(48, 2.0), np.full(48, 6.0)], "high": 1.0,
                       "block": np.arange(96) // 8}, index=index)
    plan = sens.reserve_plan(dc, "forecast")
    assert plan["low"].iloc[:48].isna().all()                   # no yesterday on day 1
    assert (plan["low"].iloc[48:] == 2.0).all()                 # day 2 plans on day 1's price
    pd.testing.assert_series_equal(plan["block"], dc["block"])  # block boundaries are known
    assert sens.reserve_plan(dc, "perfect foresight") is dc



def test_break_even_volatility_searches_below_one_when_already_profitable(stub_revenue):
    # Cheap enough to pay at today's spreads, not at a quarter of them: f* lies in (0.25, 1).
    a = load_assumptions()
    cheap = replace(a, capex_energy=a.capex_energy * 0.3, capex_power=a.capex_power * 0.3)
    f = sens.break_even_volatility(cheap)
    assert 0.25 < f < 1.0
    assert sens.project_npv(cheap, sens.Scenario(volatility=f)) == pytest.approx(0.0, abs=50_000)


def test_scenario_year_trades_that_year_on_a_forecast_fitted_the_year_before():
    # Daily shape whose amplitude doubles from 2024 to 2025: the year field picks the
    # traded year, and only prices of that year are settled.
    index = pd.date_range("2023-01-01", "2026-01-01", freq="30min", tz="UTC", inclusive="left")
    hours = index.hour + index.minute / 60
    amplitude = np.where(index.year >= 2025, 60.0, 30.0)
    history = pd.Series(70 + amplitude * np.sin(2 * np.pi * hours / 24), index=index)
    revenue = {y: sens.annual_net_revenue(sens.Scenario(strategy="perfect foresight", year=y), history)
               for y in (2024, 2025)}
    assert revenue[2025] > 1.9 * revenue[2024] > 0
    forecast = sens.annual_net_revenue(sens.Scenario(year=2024), history)
    assert 0 < forecast <= revenue[2024] + 1e-6


def test_guess_table_moves_each_guess_both_ways(stub_revenue):
    a = load_assumptions()
    table = sens.guess_table(a)
    assert set(table["input"]) == {"fixed O&M", "round-trip losses", "design size (power and energy)",
                                   "energy at fixed power"}
    assert len(table) == 4 * len(sens.CASES) * len(sens.STRATEGIES)
    om = table[table["input"] == "fixed O&M"].iloc[0]
    assert om["npv_low"] > om["npv_base"] > om["npv_high"]          # cheaper upkeep, higher NPV
    # Stubbed revenue ignores the design, so a bigger battery only adds capex.
    size = table[table["input"] == "design size (power and energy)"].iloc[0]
    assert size["npv_low"] > size["npv_base"] > size["npv_high"]
