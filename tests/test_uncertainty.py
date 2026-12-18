"""Tests for src/uncertainty.py: value of information and the block-bootstrap Monte Carlo."""

import numpy as np
import pandas as pd
import pytest

import optimiser as m
from battery_lp import SAMPLE_PRICES
from backtest import schedule_year
from uncertainty import (PERFECT, PERIODS_PER_DAY, block_bootstrap, simulate_profits,
                         value_of_information)

DAY = np.repeat(SAMPLE_PRICES, 2)


def series(values: np.ndarray, start: str = "2025-01-01") -> pd.Series:
    index = pd.date_range(start, periods=len(values), freq="30min", tz="UTC")
    return pd.Series(values, index=index)


def test_bootstrap_copies_whole_aligned_blocks():
    errors = np.arange(10 * PERIODS_PER_DAY, dtype=float)    # value = position, so copies are traceable
    paths = block_bootstrap(errors, n_years=50, block_days=2, rng=np.random.default_rng(0))
    assert paths.shape == (50, len(errors))
    block = 2 * PERIODS_PER_DAY
    starts = paths[:, ::block]
    assert np.all(starts % PERIODS_PER_DAY == 0)              # every block starts at midnight
    for i in range(0, len(errors), block):                    # and is a contiguous copy
        chunk = paths[:, i:i + block]
        np.testing.assert_array_equal(chunk, chunk[:, :1] + np.arange(chunk.shape[1]))


def test_bootstrap_never_draws_missing_errors():
    errors = np.zeros(10 * PERIODS_PER_DAY)
    errors[3 * PERIODS_PER_DAY + 5] = np.nan
    paths = block_bootstrap(errors, n_years=200, block_days=1, rng=np.random.default_rng(1))
    assert not np.isnan(paths).any()


def test_bootstrap_needs_a_complete_block():
    with pytest.raises(ValueError, match="no complete block"):
        block_bootstrap(np.full(PERIODS_PER_DAY, np.nan), 1, 1, np.random.default_rng(0))


def test_simulated_profit_moves_with_the_errors_on_the_traded_energy():
    plan = series(np.tile(DAY, 14))
    schedule = schedule_year(plan, "lp")
    base = m.schedule_profit(plan.to_numpy(), schedule["charge_mw"].to_numpy(),
                             schedule["discharge_mw"].to_numpy(), m.DT_GB)
    zero = simulate_profits(plan, schedule, plan * 0.0, n_years=5)
    assert zero == pytest.approx(np.full(5, base))
    # A constant error e adds e * (energy sold - energy bought) to every year.
    e = 7.0
    net = ((schedule["discharge_mw"] - schedule["charge_mw"]) * m.DT_GB).sum()
    shifted = simulate_profits(plan, schedule, plan * 0.0 + e, n_years=5)
    assert shifted == pytest.approx(np.full(5, base + e * net))


def test_value_of_information_table():
    # Within one day perfect foresight is optimal from the same start; across days it is not
    # guaranteed (a plan may carry charge overnight by luck), so this checks typical cases.
    rng = np.random.default_rng(2)
    prices = series(np.tile(DAY, 7) + rng.normal(0, 15, 7 * len(DAY)))
    forecasts = {"noisy": prices + rng.normal(0, 30, len(prices)),
                 "flat shape": series(np.tile(DAY, 7))}
    table, schedules = value_of_information(prices, forecasts)
    assert list(table.index) == [PERFECT, "noisy", "flat shape"]
    assert table.loc[PERFECT, "gap"] == 0.0 and table.loc[PERFECT, "mae"] == 0.0
    assert (table["gap"] >= -1e-6).all()
    assert set(schedules) == set(table.index)
