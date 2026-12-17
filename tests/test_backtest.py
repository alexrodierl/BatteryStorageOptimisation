"""Tests for the year backtest in src/backtest.py. Synthetic prices, no network needed."""

import numpy as np
import pandas as pd
import pytest

import battery_lp as m
from backtest import equivalent_cycles, run_backtest, uplift_pct

PERIODS_PER_DAY = 48   # January: London time equals UTC, so no clock change
TOL = 1e-5

# Day 1 ends with negative prices (worth charging into the night); day 2 opens expensive.
DAY_1 = np.r_[np.repeat(m.SAMPLE_PRICES[:-2], 2), [-30.0] * 4]
DAY_2 = np.r_[[150.0] * 4, np.repeat(m.SAMPLE_PRICES[2:], 2)]
DAY_3 = np.repeat(m.SAMPLE_PRICES, 2)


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
    stored = 4 * m.P_MAX * m.DT_GB * m.ETA_C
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


def test_counts_simultaneous_charge_and_discharge():
    burn = np.r_[[-80.0] * 12, [50.0] * 36]      # above -90, so only without wear
    assert run_backtest(series(burn), deg_cost=0.0)["lp_simultaneous_periods"].iloc[0] > 0
    assert run_backtest(series(burn), deg_cost=10.0)["lp_simultaneous_periods"].iloc[0] == 0


def test_lp_beats_naive_over_the_period(three_days):
    assert three_days["lp_profit"].sum() >= three_days["naive_profit"].sum()


def test_uplift_and_cycles():
    assert uplift_pct(150.0, 100.0) == pytest.approx(50.0)
    assert equivalent_cycles(m.E_MAX * m.ETA_D) == pytest.approx(1.0)
