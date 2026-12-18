"""Tests for the year backtest in src/backtest.py. Synthetic prices, no network needed."""

import numpy as np
import pandas as pd
import pytest

import optimiser as m
from battery_lp import SAMPLE_PRICES
from backtest import (daily_summary, equivalent_cycles, next_day_value, run_backtest, schedule_year,
                      uplift_pct)

PERIODS_PER_DAY = 48   # January: London time equals UTC, so no clock change
TOL = 1e-5

# Day 1 ends with negative prices (worth charging into the night); day 2 opens expensive.
DAY_1 = np.r_[np.repeat(SAMPLE_PRICES[:-2], 2), [-30.0] * 4]
DAY_2 = np.r_[[150.0] * 4, np.repeat(SAMPLE_PRICES[2:], 2)]
DAY_3 = np.repeat(SAMPLE_PRICES, 2)


def series(*day_arrays: np.ndarray) -> pd.Series:
    values = np.concatenate(day_arrays)
    index = pd.date_range("2025-01-01", periods=len(values), freq="30min", tz="UTC")
    return pd.Series(values, index=index)


@pytest.fixture(scope="module")
def three_days():
    return run_backtest(series(DAY_1, DAY_2, DAY_3))


def test_one_row_per_day(three_days):
    assert list(three_days.index.strftime("%Y-%m-%d")) == ["2025-01-01", "2025-01-02", "2025-01-03"]
    assert (three_days["periods"] == PERIODS_PER_DAY).all()


def test_each_day_starts_from_the_previous_days_charge(three_days):
    # Rebuild the chain by hand: day 1 from empty, then each day from yesterday's end.
    soc_lp = soc_naive = 0.0
    for day, (_, row) in zip([DAY_1, DAY_2, DAY_3], three_days.iterrows()):
        _, _, s, lp = m.optimise(day, m.DT_GB, soc_start=soc_lp, soc_end=None)
        _, _, sn, naive = m.naive_schedule(day, m.DT_GB, soc_start=soc_naive)
        assert row["lp_profit"] == pytest.approx(lp)
        assert row["naive_profit"] == pytest.approx(naive)
        soc_lp, soc_naive = s[-1], sn[-1]


def test_charge_bought_at_negative_prices_is_carried_overnight(three_days):
    # Four negative half-hours at full power store 4 * P_MAX * DT_GB * ETA_C (just under full).
    stored = 4 * m.DEFAULT_BATTERY.power_mw * m.DT_GB * m.DEFAULT_BATTERY.eta_c
    assert three_days["lp_soc_end"].iloc[0] == pytest.approx(stored, abs=TOL)


def test_day_with_missing_prices_idles_and_keeps_its_charge():
    gap = DAY_2.copy()
    gap[10] = np.nan
    out = run_backtest(series(DAY_1, gap, DAY_3))
    day2 = out.iloc[1]
    assert day2["missing_periods"] == 1
    assert day2["lp_profit"] == 0.0 and day2["naive_profit"] == 0.0
    assert day2["lp_soc_end"] == pytest.approx(out["lp_soc_end"].iloc[0])
    assert day2["naive_soc_end"] == pytest.approx(out["naive_soc_end"].iloc[0])


def test_never_charges_and_discharges_at_once_even_without_wear():
    burn = np.r_[[-80.0] * 12, [50.0] * 36]      # the plain LP burns energy here at k = 0
    for k in (0.0, 10.0):
        assert run_backtest(series(burn), deg_cost=k)["lp_simultaneous_periods"].iloc[0] == 0


def test_lp_beats_naive_over_the_period(three_days):
    assert three_days["lp_profit"].sum() >= three_days["naive_profit"].sum()


def test_uplift_and_cycles():
    assert uplift_pct(150.0, 100.0) == pytest.approx(50.0)
    assert equivalent_cycles(m.DEFAULT_BATTERY.energy_mwh * m.DEFAULT_BATTERY.eta_d) == pytest.approx(1.0)


# --- planning on a forecast and valuing charge at midnight -------------------

def test_planning_on_the_real_prices_is_perfect_foresight(three_days):
    prices = series(DAY_1, DAY_2, DAY_3)
    planned = daily_summary(prices, schedule_year(prices, "lp", plan_prices=prices))
    assert planned["profit"].to_numpy() == pytest.approx(three_days["lp_profit"].to_numpy())


def test_a_schedule_planned_on_a_forecast_is_feasible_and_paid_real_prices():
    prices = series(DAY_1, DAY_2, DAY_3)
    forecast = series(DAY_3, DAY_1, DAY_2)                 # wrong on purpose
    schedule = schedule_year(prices, "lp", plan_prices=forecast)
    c, d, s = (schedule[k].to_numpy() for k in ("charge_mw", "discharge_mw", "soc_mwh"))
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)
    assert np.all(c <= m.DEFAULT_BATTERY.power_mw + TOL) and np.all(d <= m.DEFAULT_BATTERY.power_mw + TOL)
    previous = np.r_[0.0, s[:-1]]                          # charge carried across midnight
    assert np.allclose(s, m.next_soc(previous, c, d, m.DT_GB), atol=TOL)
    daily = daily_summary(prices, schedule)
    assert daily["profit"].sum() == pytest.approx(m.schedule_profit(prices.to_numpy(), c, d, m.DT_GB))
    perfect = daily_summary(prices, schedule_year(prices, "lp"))["profit"].sum()
    assert daily["profit"].sum() <= perfect + 1e-6


def test_a_day_without_a_plan_is_idle():
    prices = series(DAY_1, DAY_2, DAY_3)
    plan = prices.copy()
    plan.iloc[48 + 5] = np.nan
    daily = daily_summary(prices, schedule_year(prices, "lp", plan_prices=plan))
    assert list(daily["idle"]) == [False, True, False]
    assert daily["profit"].iloc[1] == 0.0


def test_valued_charge_is_kept_overnight():
    prices = series(DAY_3, DAY_3)
    high = pd.Series({pd.Timestamp("2025-01-01").date(): 500.0})
    out = run_backtest(prices, stored_value=high)
    assert out["lp_soc_end"].iloc[0] == pytest.approx(m.DEFAULT_BATTERY.energy_mwh, abs=TOL)
    assert run_backtest(prices)["lp_soc_end"].iloc[0] == pytest.approx(0.0, abs=TOL)


def test_next_day_value_belongs_to_the_previous_day():
    prices = series(DAY_1, DAY_2, DAY_3)
    values = next_day_value(prices)
    days = [pd.Timestamp(d).date() for d in ("2024-12-31", "2025-01-01", "2025-01-02")]
    assert list(values.index) == days
    assert values.iloc[1] == pytest.approx(m.stored_energy_value(DAY_2, m.DT_GB))


def test_unknown_strategy_is_refused():
    with pytest.raises(ValueError, match="unknown strategy"):
        schedule_year(series(DAY_3), "clever")


def test_mean_price_rule_values_storage_at_the_average_sale():
    prices = series(DAY_1, DAY_2, DAY_3)
    values = next_day_value(prices, method="mean")
    assert values.iloc[1] == pytest.approx(m.DEFAULT_BATTERY.eta_d * (DAY_2.mean() - m.DEGRADATION_COST))


def test_mean_price_rule_is_above_the_shadow_price_on_a_shaped_day():
    # The next day can also buy at its trough, so stored energy is worth less than the mean.
    prices = series(DAY_3, DAY_3)
    assert next_day_value(prices, method="mean").iloc[1] > next_day_value(prices).iloc[1]


def test_unknown_value_method_is_refused():
    with pytest.raises(ValueError, match="unknown method"):
        next_day_value(series(DAY_3), method="median")


def flat_reserve(prices: pd.Series, low: float, high: float) -> pd.DataFrame:
    """DC prices on the same grid, in 4-hour blocks."""
    block = (np.arange(len(prices)) // 8).astype(np.int64)
    return pd.DataFrame({"low": low, "high": high, "block": block}, index=prices.index)


def test_stacked_year_reserves_power_and_respects_limits():
    prices = series(DAY_1, DAY_2, DAY_3)
    schedule = schedule_year(prices, "lp", reserve_plan=flat_reserve(prices, 5.0, 3.0), headroom=False)
    b = m.DEFAULT_BATTERY
    assert (schedule["reserve_low_mw"] > 0).any() and (schedule["reserve_high_mw"] > 0).any()
    assert (schedule["discharge_mw"] + schedule["reserve_low_mw"] <= b.power_mw + TOL).all()
    assert (schedule["charge_mw"] + schedule["reserve_high_mw"] <= b.power_mw + TOL).all()
    assert schedule["soc_mwh"].between(-TOL, b.energy_mwh + TOL).all()


def test_free_reserve_gives_the_arbitrage_schedule():
    prices = series(DAY_1, DAY_2, DAY_3)
    plain = daily_summary(prices, schedule_year(prices, "lp"))["profit"].sum()
    stacked = schedule_year(prices, "lp", reserve_plan=flat_reserve(prices, 0.0, 0.0), headroom=False)
    assert daily_summary(prices, stacked)["profit"].sum() == pytest.approx(plain, rel=1e-6)
    assert (schedule_year(prices, "lp")[["reserve_low_mw", "reserve_high_mw"]] == 0).all().all()


def test_only_the_lp_can_stack_reserve():
    prices = series(DAY_3)
    with pytest.raises(ValueError):
        schedule_year(prices, "naive", reserve_plan=flat_reserve(prices, 5.0, 3.0))


def test_stacking_runs_on_efa_days_so_a_block_over_midnight_holds_one_level():
    # Two EFA days, 23:00 on 31 December to 23:00 on 2 January (GMT = UTC). The block from
    # 23:00 to 03:00 crosses midnight; on calendar days its two parts were separate LPs.
    values = np.r_[[-20.0] * 2, DAY_3, DAY_3[:-2]]
    prices = pd.Series(values, index=pd.date_range("2024-12-31 23:00", periods=len(values),
                                                   freq="30min", tz="UTC"))
    reserve = flat_reserve(prices, 6.0, 4.0)
    schedule = schedule_year(prices, "lp", reserve_plan=reserve)
    assert sorted(set(schedule["date"].astype(str))) == ["2025-01-01", "2025-01-02"]
    for side in ("reserve_low_mw", "reserve_high_mw"):
        per_block = schedule[side].groupby(reserve["block"]).nunique()
        assert (per_block == 1).all()
