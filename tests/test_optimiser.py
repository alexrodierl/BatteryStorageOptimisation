"""Tests for src/optimiser.py, the battery LP: physical feasibility first, then economics."""

import numpy as np
import pytest

import optimiser as m
from battery_lp import SAMPLE_PRICES

TOL = 1e-5


@pytest.fixture(scope="module")
def solution():
    return m.optimise(SAMPLE_PRICES)


def test_power_limits(solution):
    c, d, _, _ = solution
    assert np.all(c >= -TOL) and np.all(c <= m.DEFAULT_BATTERY.power_mw + TOL)
    assert np.all(d >= -TOL) and np.all(d <= m.DEFAULT_BATTERY.power_mw + TOL)


def test_state_of_charge_within_capacity(solution):
    _, _, s, _ = solution
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)


def check_energy_balance(c, d, s, dt, soc_start=m.DEFAULT_BATTERY.soc_0):
    previous = np.concatenate([[soc_start], s[:-1]])
    assert np.allclose(s, m.next_soc(previous, c, d, dt), atol=TOL)


def test_energy_balance_holds(solution):
    c, d, s, _ = solution
    check_energy_balance(c, d, s, m.DT)


def test_ends_at_starting_charge(solution):
    _, _, s, _ = solution
    assert s[-1] == pytest.approx(m.DEFAULT_BATTERY.soc_0, abs=TOL)


def test_profit_matches_schedule(solution):
    # Revenue minus degradation, at the default cost per MWh discharged.
    c, d, _, profit = solution
    expected = np.sum((SAMPLE_PRICES * (d - c) - m.DEGRADATION_COST * d) * m.DT)
    assert profit == pytest.approx(expected, rel=1e-6)
    assert profit == pytest.approx(m.schedule_profit(SAMPLE_PRICES, c, d, m.DT), rel=1e-6)


def test_flat_prices_give_no_profit():
    # With losses and no spread, every cycle loses money, so the best plan is to do nothing.
    _, _, _, profit = m.optimise(np.full(24, 50.0))
    assert profit == pytest.approx(0.0, abs=1e-6)


def test_spread_below_efficiency_threshold_is_not_traded():
    # A cycle pays only if p_sell * ETA_RT > p_buy. Here 55 * 0.9 = 49.5 < 50.
    prices = np.array([50.0] * 12 + [55.0] * 12)
    _, _, _, profit = m.optimise(prices)
    assert profit == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("periods", [46, 48, 50])   # GB days, including both clock changes
def test_half_hourly_schedule_is_feasible(periods):
    prices = np.resize(np.repeat(SAMPLE_PRICES, 2), periods)
    c, d, s, _ = m.optimise(prices, dt=m.DT_GB)
    check_energy_balance(c, d, s, m.DT_GB)
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)
    assert s[-1] == pytest.approx(m.DEFAULT_BATTERY.soc_0, abs=TOL)


def test_profit_does_not_depend_on_period_length():
    # The same hourly prices written as half-hours describe the same day.
    _, _, _, hourly = m.optimise(SAMPLE_PRICES, dt=1.0)
    _, _, _, half_hourly = m.optimise(np.repeat(SAMPLE_PRICES, 2), dt=0.5)
    assert half_hourly == pytest.approx(hourly, rel=1e-6)


# --- degradation and state of charge between days ----------------------------

def test_degradation_cost_reduces_cycling_and_profit():
    throughput, profits = [], []
    for k in [0.0, 5.0, 10.0, 20.0, 50.0]:
        _, d, _, profit = m.optimise(SAMPLE_PRICES, deg_cost=k)
        throughput.append(d.sum() * m.DT)
        profits.append(profit)
    assert np.all(np.diff(throughput) <= TOL)
    assert np.all(np.diff(profits) < 0)


def simultaneous(c, d):
    return int(np.sum(np.minimum(c, d) > TOL))


def relaxed(prices, deg_cost):
    """The plain LP (no binary variable) for a self-contained day: (c, d, profit)."""
    T, b = len(prices), m.DEFAULT_BATTERY
    res = m._solve(prices, m.DT, deg_cost, b.soc_0, b.soc_0, 0.0, b, exclusive=False)
    c, d = res.x[:T], res.x[T:2 * T]
    return c, d, m.schedule_profit(prices, c, d, m.DT, deg_cost)


BURN_DAY = np.array([-80.0] * 6 + [50.0] * 18)      # above -90: burning pays only without wear
DEEP_BURN_DAY = np.array([-200.0] * 6 + [50.0] * 18)  # below -90: burning pays even at k = 10


def test_without_degradation_the_plain_lp_burns_energy_at_negative_prices():
    # Item 6 of the debt log: once full, charging and discharging together turns
    # paid-for energy into losses, which earns |p| * (1 - ETA_RT) per MWh charged.
    c, d, _ = relaxed(BURN_DAY, deg_cost=0.0)
    assert simultaneous(c, d) > 0


def test_degradation_stops_simultaneous_charge_and_discharge_above_threshold():
    # Threshold -k * ETA_RT / (1 - ETA_RT) = -90 at k = 10, so -80 is not worth burning.
    c, d, _ = relaxed(BURN_DAY, deg_cost=10.0)
    assert simultaneous(c, d) == 0


def test_degradation_does_not_stop_it_below_threshold():
    # The linear cost is not a guarantee: at -200 the plain LP still burns.
    c, d, _ = relaxed(DEEP_BURN_DAY, deg_cost=10.0)
    assert simultaneous(c, d) > 0


@pytest.mark.parametrize("prices, k", [(BURN_DAY, 0.0), (DEEP_BURN_DAY, 10.0)])
def test_binary_variable_forbids_charging_and_discharging_at_once(prices, k):
    # Where the plain LP burns energy, optimise() re-solves as a MILP: one direction per
    # period, still feasible, and never more profitable than the relaxation it tightens.
    c, d, s, profit = m.optimise(prices, deg_cost=k)
    assert simultaneous(c, d) == 0
    check_energy_balance(c, d, s, m.DT, m.DEFAULT_BATTERY.soc_0)
    assert np.all(c <= m.DEFAULT_BATTERY.power_mw + TOL) and np.all(d <= m.DEFAULT_BATTERY.power_mw + TOL)
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)
    assert s[-1] == pytest.approx(m.DEFAULT_BATTERY.soc_0, abs=TOL)
    assert profit < relaxed(prices, k)[2] - 1.0


def test_binary_variable_is_not_used_when_the_lp_already_does_one_thing_at_a_time():
    # Identical to the plain LP on an ordinary day: the MILP is only a fallback.
    c, d, _, profit = m.optimise(SAMPLE_PRICES)
    rc, rd, rprofit = relaxed(SAMPLE_PRICES, m.DEGRADATION_COST)
    np.testing.assert_allclose(c, np.round(rc, 6), atol=1e-9)
    assert profit == pytest.approx(rprofit)


def test_stacked_lp_also_charges_or_discharges_never_both():
    reserve = m.Reserve(low=np.full(24, 1.0), high=np.full(24, 1.0), blocks=np.repeat(np.arange(6), 4))
    c, d, *_ = m.optimise_stacked(DEEP_BURN_DAY, reserve, deg_cost=10.0)
    assert simultaneous(c, d) == 0


@pytest.mark.parametrize("soc_start", [0.0, m.DEFAULT_BATTERY.energy_mwh])
def test_starts_from_given_charge_and_may_end_anywhere(soc_start):
    c, d, s, _ = m.optimise(SAMPLE_PRICES, soc_start=soc_start, soc_end=None)
    check_energy_balance(c, d, s, m.DT, soc_start)
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)


def test_free_end_of_day_sells_what_is_left():
    # Stored energy has no value after the last period, and the last price (66) beats the wear cost.
    _, _, s, _ = m.optimise(SAMPLE_PRICES, soc_end=None)
    assert s[-1] == pytest.approx(0.0, abs=TOL)


# --- naive_schedule --------------------------------------------------------

def test_naive_matches_hand_calculation_from_empty():
    # Hourly sample day, n = ceil(100 / (ETA_C * 50)) = 3 periods each way.
    # Charge at t12 (48), t13 (41), t14 (45); discharge at t17 (118), t18 (135), t19 (121).
    # In time order: 50 MW, 50 MW, then the rest to fill (100 / ETA_C - 100);
    # sell 50 MW at 118, then what remains (100 * ETA_D - 50) at 135; empty by t19.
    top_up = 100 / m.DEFAULT_BATTERY.eta_c - 100
    last_sale = 100 * m.DEFAULT_BATTERY.eta_d - 50
    expected = -(48 * 50 + 41 * 50 + 45 * top_up) + 118 * 50 + 135 * last_sale
    c, d, s, profit = m.naive_schedule(SAMPLE_PRICES, deg_cost=0.0, soc_start=0.0)
    assert profit == pytest.approx(expected)
    assert s.max() == pytest.approx(m.DEFAULT_BATTERY.energy_mwh)          # uses the whole battery
    assert s[-1] == pytest.approx(0.0, abs=TOL)
    assert d[19] == 0.0                               # the third sale finds it empty


def test_naive_includes_degradation_cost():
    _, d, _, free = m.naive_schedule(SAMPLE_PRICES, deg_cost=0.0)
    _, _, _, worn = m.naive_schedule(SAMPLE_PRICES, deg_cost=10.0)
    assert worn == pytest.approx(free - 10.0 * d.sum() * m.DT)


@pytest.mark.parametrize("prices, dt", [
    (SAMPLE_PRICES, m.DT),
    (SAMPLE_PRICES[::-1].copy(), m.DT),              # dear periods first: sells, then refills
    (np.repeat(SAMPLE_PRICES, 2), m.DT_GB),
    (np.array([-20.0] * 4 + [30.0] * 4), m.DT),
])
@pytest.mark.parametrize("soc_start", [0.0, m.DEFAULT_BATTERY.soc_0, m.DEFAULT_BATTERY.energy_mwh])
def test_naive_schedule_is_physically_feasible(prices, dt, soc_start):
    c, d, s, _ = m.naive_schedule(prices, dt, soc_start=soc_start)
    assert np.all(c >= 0) and np.all(c <= m.DEFAULT_BATTERY.power_mw + TOL)
    assert np.all(d >= 0) and np.all(d <= m.DEFAULT_BATTERY.power_mw + TOL)
    assert np.all(s >= -TOL) and np.all(s <= m.DEFAULT_BATTERY.energy_mwh + TOL)
    check_energy_balance(c, d, s, dt, soc_start)
    assert simultaneous(c, d) == 0


def test_naive_stays_idle_on_flat_prices():
    c, d, _, profit = m.naive_schedule(np.full(24, 50.0))
    assert profit == 0.0 and not c.any() and not d.any()


def test_naive_stays_idle_below_efficiency_threshold():
    # 55 * 0.9 = 49.5 < 50: no pair pays, even before wear.
    assert m.naive_schedule(np.array([50.0] * 12 + [55.0] * 12), deg_cost=0.0)[3] == 0.0


def test_degradation_cost_can_stop_the_naive_rule():
    # 60 * 0.9 = 54 > 50 pays without wear; 0.9 * (60 - 10) = 45 < 50 does not.
    prices = np.array([50.0] * 12 + [60.0] * 12)
    assert m.naive_schedule(prices, deg_cost=0.0)[3] > 0.0
    assert m.naive_schedule(prices, deg_cost=10.0)[3] == 0.0


def test_naive_profits_from_negative_prices():
    assert m.naive_schedule(np.array([-20.0] * 4 + [30.0] * 4))[3] > 0.0


@pytest.mark.parametrize("prices, dt", [
    (SAMPLE_PRICES, m.DT),
    (np.repeat(SAMPLE_PRICES, 2), m.DT_GB),
    (np.full(24, -10.0), m.DT),
    (np.array([-20.0, 30.0] * 24), m.DT_GB),
    (np.random.default_rng(0).normal(60, 40, 48), m.DT_GB),
])
@pytest.mark.parametrize("soc_start", [0.0, m.DEFAULT_BATTERY.soc_0])
def test_naive_never_beats_the_lp_from_the_same_start(prices, dt, soc_start):
    # The naive schedule satisfies the LP's constraints when the end of day is free,
    # so it cannot beat the optimum.
    naive = m.naive_schedule(prices, dt, soc_start=soc_start)[3]
    best = m.optimise(prices, dt, soc_start=soc_start, soc_end=None)[3]
    assert naive <= best + 1e-6


def test_naive_rejects_too_few_periods():
    with pytest.raises(ValueError, match="at least 6 periods"):
        m.naive_schedule(np.array([10.0, 20.0, 30.0, 40.0, 50.0]))


# --- value of charge left at the end of the day -----------------------------

def test_terminal_value_keeps_charge_and_is_not_counted_as_cash():
    # Worth more in store than any price in the day: fill up and keep it.
    c, d, s, profit = m.optimise(SAMPLE_PRICES, soc_end=None, terminal_value=500.0)
    assert s[-1] == pytest.approx(m.DEFAULT_BATTERY.energy_mwh, abs=TOL)
    assert profit == pytest.approx(m.schedule_profit(SAMPLE_PRICES, c, d, m.DT))


def test_zero_terminal_value_matches_the_default():
    free = m.optimise(SAMPLE_PRICES, soc_end=None)
    zero = m.optimise(SAMPLE_PRICES, soc_end=None, terminal_value=0.0)
    assert zero[3] == pytest.approx(free[3])


@pytest.mark.parametrize("soc", [10.0, m.DEFAULT_BATTERY.soc_0, 90.0])
def test_stored_energy_value_is_the_slope_of_best_profit(soc):
    # The shadow price equals the finite-difference slope dV/ds of the day's best profit.
    step = 0.5                                         # MWh
    best = [m.optimise(SAMPLE_PRICES, soc_start=s, soc_end=None)[3] for s in (soc - step, soc + step)]
    slope = (best[1] - best[0]) / (2 * step)
    assert m.stored_energy_value(SAMPLE_PRICES, soc=soc) == pytest.approx(slope, rel=1e-4)


def test_stored_energy_on_a_flat_day_is_worth_its_sale_price():
    # One MWh in store delivers ETA_D MWh to the grid at p, less wear: ETA_D * (p - k).
    p = 80.0
    assert m.stored_energy_value(np.full(48, p), m.DT_GB) == pytest.approx(m.DEFAULT_BATTERY.eta_d * (p - m.DEGRADATION_COST))


def test_stored_energy_value_falls_as_the_battery_fills():
    # V is concave: each extra MWh is sold in a worse period or spares a cheaper purchase.
    values = [m.stored_energy_value(SAMPLE_PRICES, soc=s) for s in (5.0, 50.0, 95.0)]
    assert values[0] >= values[1] >= values[2]


# ---------------------------------------------------------------------------
# Revenue stacking: arbitrage plus frequency-response availability
# ---------------------------------------------------------------------------
T_SAMPLE = len(SAMPLE_PRICES)
BLOCK_PERIODS = 4                          # hourly sample day: 4-hour EFA blocks
B = m.DEFAULT_BATTERY


def reserve(low: float, high: float, headroom: bool = True, T: int = T_SAMPLE) -> m.Reserve:
    """Flat availability prices (GBP per MW per hour) in 4-period blocks."""
    return m.Reserve(np.full(T, low), np.full(T, high), np.arange(T) // BLOCK_PERIODS,
                     headroom=headroom)


def test_reserve_revenue_is_price_times_power_times_time():
    assert m.reserve_revenue(np.array([2.0, 4.0]), np.array([10.0, 5.0]), 0.5) == pytest.approx(20.0)


def test_reserve_needs_one_value_per_period():
    with pytest.raises(ValueError):
        m.Reserve(np.zeros(3), np.zeros(3), np.zeros(2))


def test_free_reserve_changes_nothing():
    # At a zero availability price the stacked LP is the arbitrage LP.
    *_, profit = m.optimise_stacked(SAMPLE_PRICES, reserve(0.0, 0.0, headroom=False))
    assert profit == pytest.approx(m.optimise(SAMPLE_PRICES)[3], rel=1e-6)


def test_reserve_shares_power_with_trading():
    c, d, s, r_low, r_high, profit = m.optimise_stacked(SAMPLE_PRICES, reserve(5.0, 3.0, headroom=False))
    assert np.all(d + r_low <= B.power_mw + TOL) and np.all(c + r_high <= B.power_mw + TOL)
    assert np.all(r_low >= -TOL) and np.all(r_high >= -TOL)
    check_energy_balance(c, d, s, m.DT)
    expected = (m.schedule_profit(SAMPLE_PRICES, c, d, m.DT)
                + m.reserve_revenue(np.full(T_SAMPLE, 5.0), r_low, m.DT)
                + m.reserve_revenue(np.full(T_SAMPLE, 3.0), r_high, m.DT))
    assert profit == pytest.approx(expected, rel=1e-6)


def test_reserve_is_constant_within_a_block():
    *_, r_low, r_high, _ = m.optimise_stacked(SAMPLE_PRICES, reserve(5.0, 3.0, headroom=False))
    for r in (r_low, r_high):
        assert np.allclose(r.reshape(-1, BLOCK_PERIODS), r.reshape(-1, BLOCK_PERIODS)[:, :1], atol=TOL)


def test_dear_reserve_takes_all_the_power():
    # Paid far more for availability than any spread, the battery reserves its full
    # power both ways and stops trading.
    c, d, _, r_low, r_high, _ = m.optimise_stacked(SAMPLE_PRICES, reserve(1000.0, 1000.0, headroom=False))
    assert np.allclose(r_low, B.power_mw) and np.allclose(r_high, B.power_mw)
    assert np.allclose(c, 0.0) and np.allclose(d, 0.0)


def test_headroom_rows_have_the_right_shape():
    A, b = m.reserve_headroom(T_SAMPLE, B.soc_0, m.RESERVE_DURATION_H, B)
    assert A.shape == (4 * T_SAMPLE, 5 * T_SAMPLE) and b.shape == (4 * T_SAMPLE,)


@pytest.mark.parametrize("soc_start", [0.0, B.soc_0, B.energy_mwh])
def test_reserve_always_has_energy_and_room_to_deliver(soc_start):
    # At every moment of every period (both ends of it) the store holds the energy a full
    # DC Low call needs, and has the room a full DC High call fills, for duration_h hours.
    tau = 1.0                                  # a long duration so the headroom binds
    res = m.Reserve(np.full(T_SAMPLE, 8.0), np.full(T_SAMPLE, 6.0), np.arange(T_SAMPLE) // BLOCK_PERIODS,
                    duration_h=tau)
    c, d, s, r_low, r_high, _ = m.optimise_stacked(SAMPLE_PRICES, res, soc_start=soc_start, soc_end=None)
    s_before = np.concatenate([[soc_start], s[:-1]])
    for level in (s_before, s):
        assert np.all(r_low * tau / B.eta_d <= level + TOL)
        assert np.all(B.eta_c * r_high * tau <= B.energy_mwh - level + TOL)
    check_energy_balance(c, d, s, m.DT, soc_start)


def test_an_empty_battery_cannot_offer_dc_low_at_once():
    # Starting empty, the first period has no energy at its start, so no DC Low there,
    # however well it pays: this checks the s_{-1} = soc_start term.
    *_, r_low, _, _ = m.optimise_stacked(SAMPLE_PRICES, reserve(1000.0, 0.0), soc_start=0.0, soc_end=None)
    assert r_low[0] == pytest.approx(0.0, abs=TOL)


def test_a_full_battery_cannot_offer_dc_high_at_once():
    # Mirror of the empty case: starting full there is no room to absorb a DC High call.
    *_, r_high, _ = m.optimise_stacked(SAMPLE_PRICES, reserve(0.0, 1000.0), soc_start=B.energy_mwh,
                                       soc_end=None)
    assert r_high[0] == pytest.approx(0.0, abs=TOL)


def test_headroom_costs_something_when_it_binds():
    relaxed = m.optimise_stacked(SAMPLE_PRICES, reserve(8.0, 6.0, headroom=False))[-1]
    exact = m.optimise_stacked(SAMPLE_PRICES, m.Reserve(np.full(T_SAMPLE, 8.0), np.full(T_SAMPLE, 6.0),
                                                          np.arange(T_SAMPLE) // BLOCK_PERIODS,
                                                          duration_h=1.0))[-1]
    assert exact < relaxed - 1.0


@pytest.mark.parametrize("soc_start", [5.0, B.soc_0, 95.0])
def test_dear_reserve_never_exceeds_what_the_store_can_deliver(soc_start):
    # Paid far more for availability than any spread, the LP wants all the reserve it can
    # hold. Starting nearly empty (DC Low) or nearly full (DC High), the headroom binds:
    # reserve may not exceed what the stored energy, or the free room, can deliver for
    # duration_h hours, at the start or the end of any period.
    tau = m.RESERVE_DURATION_H
    c, d, s, r_low, r_high, _ = m.optimise_stacked(SAMPLE_PRICES, reserve(1e4, 1e4),
                                                   soc_start=soc_start, soc_end=None)
    s_before = np.concatenate([[soc_start], s[:-1]])
    for level in (s_before, s):
        assert np.all(r_low * tau / B.eta_d <= level + TOL)
        assert np.all(B.eta_c * r_high * tau <= B.energy_mwh - level + TOL)
    assert np.all(d + r_low <= B.power_mw + TOL) and np.all(c + r_high <= B.power_mw + TOL)
    check_energy_balance(c, d, s, m.DT, soc_start)
    if soc_start != B.soc_0:
        # Nearly empty or nearly full, the headroom binds: the first block cannot hold
        # full power both ways, however well reserve pays.
        assert r_low[0] + r_high[0] < 2 * B.power_mw - 1.0


def test_headroom_band_holds_the_stacked_schedule_at_both_ends_of_every_period():
    prices = np.repeat(SAMPLE_PRICES, 2)
    reserve = m.Reserve(low=np.full(48, 8.0), high=np.full(48, 6.0), blocks=np.repeat(np.arange(6), 8))
    b = m.DEFAULT_BATTERY
    c, d, s, r_low, r_high, _ = m.optimise_stacked(prices, reserve, dt=m.DT_GB)
    floor, ceiling = m.headroom_band(r_low, r_high, reserve.duration_h, b)
    previous = np.concatenate([[b.soc_0], s[:-1]])
    for ends in (previous, s):
        assert np.all(ends >= floor - TOL) and np.all(ends <= ceiling + TOL)
    assert np.any(np.isclose(np.minimum(s - floor, ceiling - s), 0.0, atol=1e-4))   # it binds somewhere
