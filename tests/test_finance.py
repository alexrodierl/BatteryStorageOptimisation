"""Tests for src/finance.py: cash flows, NPV, IRR, payback, LCOS and the config."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

import battery_lp as m
from battery import Battery
from finance import (FinanceAssumptions, TradingYear, augmentation_costs, capacity_profile,
                     capex, cash_flows, evaluate, irr, lcos, load_assumptions, npv, npv_distribution,
                     payback_years, returns, trading_year)

SIMPLE = FinanceAssumptions(capex_energy=100.0, capex_power=0.0, fixed_om=0.0, capacity_fade=0.0,
                            augmentation_year=0, augmentation_cost=0.0, life=10, discount_rate=0.1)


def test_config_loads():
    a = load_assumptions()
    assert a.life == 15 and 0 < a.discount_rate < 1


def test_config_missing_an_entry_is_refused(tmp_path):
    bad = tmp_path / "a.toml"
    bad.write_text('[finance.life]\nvalue = 15\nunit = "y"\nstatus = "guess"\nsource = "x"\n')
    with pytest.raises(ValueError, match="lacks finance entries"):
        load_assumptions(bad)


def test_capex_adds_energy_and_power_parts():
    a = replace(SIMPLE, capex_energy=140.0, capex_power=120.0)
    assert capex(a, Battery(50.0, 100.0, 0.9)) == pytest.approx(140 * 100_000 + 120 * 50_000)


def test_npv_of_a_known_annuity():
    # 10 years of 1 at 10 %: annuity factor (1 - 1.1^-10) / 0.1 = 6.1446
    flows = np.r_[0.0, np.ones(10)]
    assert npv(0.1, flows) == pytest.approx((1 - 1.1 ** -10) / 0.1)


def test_irr_makes_npv_zero_and_handles_no_root():
    flows = np.r_[-100.0, np.full(10, 20.0)]
    r = irr(flows)
    assert npv(r, flows) == pytest.approx(0.0, abs=1e-6)
    assert r == pytest.approx(0.15098, abs=1e-4)
    assert np.isnan(irr(np.r_[-100.0, np.zeros(10)]))       # never repaid at any rate


def test_negative_irr_when_the_money_never_comes_back():
    flows = np.r_[-100.0, np.full(10, 8.0)]                # repays only 80
    assert irr(flows) < 0


@pytest.mark.parametrize("flows, expected", [
    (np.r_[-100.0, np.full(10, 25.0)], 4.0),
    (np.r_[-100.0, np.full(10, 40.0)], 2.5),                # part-way through year 3
    (np.r_[-100.0, np.full(10, 5.0)], np.nan),
])
def test_payback(flows, expected):
    result = payback_years(flows)
    assert (np.isnan(result) and np.isnan(expected)) or result == pytest.approx(expected)


def test_capacity_fades_and_augmentation_restores_it():
    a = replace(SIMPLE, capacity_fade=0.1, augmentation_year=4, life=6)
    np.testing.assert_allclose(capacity_profile(a), [1.0, 0.9, 0.81, 1.0, 0.9, 0.81])
    costs = augmentation_costs(replace(a, augmentation_cost=0.5), Battery(50.0, 100.0, 0.9))
    lost = 1 - 0.9 ** 3                                     # faded over three years
    assert costs[3] == pytest.approx(lost * 100_000 * 100.0 * 0.5)
    assert costs.sum() == costs[3]


def test_no_augmentation_when_its_year_is_outside_the_life():
    a = replace(SIMPLE, capacity_fade=0.1, augmentation_year=0, life=3)
    np.testing.assert_allclose(capacity_profile(a), [1.0, 0.9, 0.81])
    assert augmentation_costs(a).sum() == 0.0


def test_cash_flows_without_fade_or_costs():
    flows = cash_flows(SIMPLE, 1_000_000.0, Battery(50.0, 100.0, 0.9))
    assert flows[0] == -10_000_000.0
    np.testing.assert_allclose(flows[1:], 1_000_000.0)


def test_cash_flows_accept_one_revenue_per_year():
    revenue = np.arange(1.0, 11.0)
    flows = cash_flows(replace(SIMPLE, capex_energy=0.0), revenue)
    np.testing.assert_allclose(flows[1:], revenue)


def test_lcos_equals_price_needed_to_break_even():
    # If every MWh sold at the LCOS, revenue would exactly repay capex and costs: NPV = 0.
    a = replace(load_assumptions())
    trading = TradingYear(sales=0.0, purchases=1_000_000.0, discharged_mwh=40_000.0, charged_mwh=44_000.0)
    level = lcos(a, trading)
    at_lcos = replace(trading, sales=level * trading.discharged_mwh)
    assert npv(a.discount_rate, cash_flows(a, at_lcos.net_revenue)) == pytest.approx(0.0, abs=1.0)


def test_returns_of_a_simple_project_and_evaluate_adds_lcos():
    # 10 MWh x 100 GBP/kWh = 1m capex; 200k a year for 10 years at 10 %.
    b = Battery(5.0, 10.0, 0.9)
    r = returns(SIMPLE, 200_000.0, b)
    annuity = (1 - 1.1 ** -10) / 0.1
    assert r["capex"] == pytest.approx(1_000_000.0)
    assert r["npv"] == pytest.approx(200_000.0 * annuity - 1_000_000.0)
    assert r["payback_years"] == pytest.approx(5.0)
    assert npv(r["irr"], cash_flows(SIMPLE, 200_000.0, b)) == pytest.approx(0.0, abs=1e-3)
    trading = TradingYear(sales=300_000.0, purchases=100_000.0, discharged_mwh=3000.0, charged_mwh=3300.0)
    full = evaluate(SIMPLE, trading, b)
    assert {k: full[k] for k in r} == pytest.approx(r)
    assert full["average_sale_price"] == pytest.approx(100.0) and full["lcos"] > 0


def test_trading_year_splits_sales_and_purchases():
    index = pd.date_range("2025-01-01", periods=4, freq="30min", tz="UTC")
    prices = pd.Series([10.0, 20.0, 50.0, 60.0], index=index)
    schedule = pd.DataFrame({"charge_mw": [10.0, 10.0, 0.0, 0.0],
                             "discharge_mw": [0.0, 0.0, 8.0, 8.0]}, index=index)
    t = trading_year(prices, schedule)
    assert t.purchases == pytest.approx((10 + 20) * 10 * m.DT_GB)
    assert t.sales == pytest.approx((50 + 60) * 8 * m.DT_GB)
    assert t.discharged_mwh == pytest.approx(8.0) and t.charged_mwh == pytest.approx(10.0)
    assert t.net_revenue == pytest.approx(t.sales - t.purchases)


def test_npv_distribution_views():
    revenues = np.array([1_500_000.0, 2_500_000.0])
    independent = npv_distribution(SIMPLE, revenues, persistent=False, n_paths=2000)
    repeated = npv_distribution(SIMPLE, revenues, persistent=True, n_paths=2000)
    # Repeating one draw gives exactly two outcomes; independent years average out between them.
    assert len(np.unique(np.round(repeated))) == 2
    assert repeated.min() <= independent.min() and independent.max() <= repeated.max()
    assert independent.std() < repeated.std()
    # Both are unbiased: expected NPV = -capex + mean revenue x annuity factor.
    # Tolerances are about four standard errors (NPV sd / sqrt(paths)).
    expected = -10_000_000 + 2_000_000 * (1 - 1.1 ** -10) / 0.1
    assert independent.mean() == pytest.approx(expected, abs=100_000)
    assert repeated.mean() == pytest.approx(expected, abs=300_000)


def test_trading_year_adds_reserve_payments_to_net_revenue():
    index = pd.date_range("2025-01-01", periods=4, freq="30min", tz="UTC")
    prices = pd.Series([10.0, 20.0, 50.0, 60.0], index=index)
    schedule = pd.DataFrame({"charge_mw": [10.0, 0.0, 0.0, 0.0], "discharge_mw": [0.0, 0.0, 0.0, 9.0],
                             "reserve_low_mw": [0.0, 50.0, 20.0, 0.0],
                             "reserve_high_mw": [40.0, 50.0, 0.0, 0.0]}, index=index)
    dc = pd.DataFrame({"low": [3.0, 3.0, 4.0, 4.0], "high": [2.0, 2.0, 1.0, 1.0]}, index=index)
    t = trading_year(prices, schedule, reserve_prices=dc)
    expected = (3.0 * 50 + 4.0 * 20 + 2.0 * 40 + 2.0 * 50) * m.DT_GB
    assert t.reserve_revenue == pytest.approx(expected)
    assert t.arbitrage_revenue == pytest.approx(60.0 * 9 * m.DT_GB - 10.0 * 10 * m.DT_GB)
    assert t.net_revenue == pytest.approx(t.arbitrage_revenue + expected)
    assert trading_year(prices, schedule).reserve_revenue == 0.0      # no prices, no payment
