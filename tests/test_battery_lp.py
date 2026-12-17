"""Tests for the battery LP: physical feasibility first, then economics."""

import numpy as np
import pytest

import battery_lp as m

TOL = 1e-5


@pytest.fixture(scope="module")
def solution():
    return m.optimise(m.SAMPLE_PRICES)


def test_power_limits(solution):
    c, d, _, _ = solution
    assert np.all(c >= -TOL) and np.all(c <= m.P_MAX + TOL)
    assert np.all(d >= -TOL) and np.all(d <= m.P_MAX + TOL)


def test_state_of_charge_within_capacity(solution):
    _, _, s, _ = solution
    assert np.all(s >= -TOL) and np.all(s <= m.E_MAX + TOL)


def test_energy_balance_holds(solution):
    c, d, s, _ = solution
    previous = np.concatenate([[m.SOC_0], s[:-1]])
    expected = previous + m.ETA_C * c * m.DT - d * m.DT / m.ETA_D
    assert np.allclose(s, expected, atol=TOL)


def test_ends_at_starting_charge(solution):
    _, _, s, _ = solution
    assert s[-1] == pytest.approx(m.SOC_0, abs=TOL)


def test_profit_matches_schedule(solution):
    c, d, _, profit = solution
    prices = m.SAMPLE_PRICES
    assert profit == pytest.approx(np.sum(prices * (d - c) * m.DT), rel=1e-6)


def test_flat_prices_give_no_profit():
    # With losses and no spread, every cycle loses money, so the best plan is to do nothing.
    _, _, _, profit = m.optimise(np.full(24, 50.0))
    assert profit == pytest.approx(0.0, abs=1e-6)


def test_spread_below_efficiency_threshold_is_not_traded():
    # A cycle pays only if p_sell * ETA_RT > p_buy. Here 55 * 0.9 = 49.5 < 50.
    prices = np.array([50.0] * 12 + [55.0] * 12)
    _, _, _, profit = m.optimise(prices)
    assert profit == pytest.approx(0.0, abs=1e-6)


def test_load_prices_ignores_comments_and_blanks(tmp_path):
    f = tmp_path / "prices.csv"
    f.write_text("# header\n10\n\n20.5\n")
    assert np.array_equal(m.load_prices(f), np.array([10.0, 20.5]))


@pytest.mark.parametrize("periods", [46, 48, 50])   # GB days, including both clock changes
def test_half_hourly_schedule_is_feasible(periods):
    prices = np.resize(np.repeat(m.SAMPLE_PRICES, 2), periods)
    c, d, s, _ = m.optimise(prices, dt=m.DT_GB)
    previous = np.concatenate([[m.SOC_0], s[:-1]])
    expected = previous + m.ETA_C * c * m.DT_GB - d * m.DT_GB / m.ETA_D
    assert np.allclose(s, expected, atol=TOL)
    assert np.all(s >= -TOL) and np.all(s <= m.E_MAX + TOL)
    assert s[-1] == pytest.approx(m.SOC_0, abs=TOL)


def test_profit_does_not_depend_on_period_length():
    # The same hourly prices written as half-hours describe the same day.
    _, _, _, hourly = m.optimise(m.SAMPLE_PRICES, dt=1.0)
    _, _, _, half_hourly = m.optimise(np.repeat(m.SAMPLE_PRICES, 2), dt=0.5)
    assert half_hourly == pytest.approx(hourly, rel=1e-6)


# --- naive_schedule --------------------------------------------------------

def test_naive_matches_hand_calculation_on_sample_day():
    # 50 MWh cycle over n = 2 hourly periods, 25 MWh stored each.
    # Pairs (41, 135) and (45, 121): buy e / ETA_C from the grid, sell e * ETA_D.
    e = 25.0
    expected = sum(e * (m.ETA_D * hi - lo / m.ETA_C) for lo, hi in [(41, 135), (45, 121)])
    assert m.naive_schedule(m.SAMPLE_PRICES) == pytest.approx(expected)


def test_naive_stays_idle_on_flat_prices():
    assert m.naive_schedule(np.full(24, 50.0)) == 0.0


def test_naive_stays_idle_below_efficiency_threshold():
    # 55 * 0.9 = 49.5 < 50: no pair pays.
    assert m.naive_schedule(np.array([50.0] * 12 + [55.0] * 12)) == 0.0


def test_naive_profits_from_negative_prices():
    # Paid 20 per MWh to charge, then sell at 30.
    prices = np.array([-20.0] * 4 + [30.0] * 4)
    e = 25.0
    expected = 2 * e * (m.ETA_D * 30.0 + 20.0 / m.ETA_C)
    assert m.naive_schedule(prices) == pytest.approx(expected)


def test_naive_trades_flat_negative_prices():
    # Paid 10 to take 1 MWh, pay 10 * ETA_RT to dispose of what comes out: a cycle pays.
    assert m.naive_schedule(np.full(24, -10.0)) > 0.0


def test_naive_ignores_order_of_prices():
    # The 50 MWh cycle is feasible from a half-full start whether it buys or sells first.
    assert m.naive_schedule(m.SAMPLE_PRICES[::-1]) == pytest.approx(m.naive_schedule(m.SAMPLE_PRICES))


@pytest.mark.parametrize("prices, dt", [
    (m.SAMPLE_PRICES, m.DT),
    (np.repeat(m.SAMPLE_PRICES, 2), m.DT_GB),
    (np.full(24, -10.0), m.DT),
    (np.array([-20.0, 30.0] * 24), m.DT_GB),
    (np.random.default_rng(0).normal(60, 40, 48), m.DT_GB),
])
def test_naive_never_beats_the_lp(prices, dt):
    # The naive schedule satisfies the LP's constraints, so it cannot beat the optimum.
    assert m.naive_schedule(prices, dt) <= m.optimise(prices, dt)[3] + 1e-6


def test_naive_rejects_too_few_periods():
    with pytest.raises(ValueError, match="at least 4 periods"):
        m.naive_schedule(np.array([10.0, 20.0, 30.0]))
