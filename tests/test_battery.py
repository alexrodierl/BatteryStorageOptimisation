"""Tests for src/battery.py and the LP with designs other than the reference battery."""

from dataclasses import replace

import numpy as np
import pytest

import optimiser as m
from battery_lp import SAMPLE_PRICES
from battery import DEFAULT_BATTERY, Battery

TOL = 1e-5


def test_reference_design_matches_the_published_constants():
    assert (DEFAULT_BATTERY.power_mw, DEFAULT_BATTERY.energy_mwh, DEFAULT_BATTERY.eta_rt) == (50.0, 100.0, 0.9)
    assert DEFAULT_BATTERY.eta_c * DEFAULT_BATTERY.eta_d == pytest.approx(0.9)
    assert DEFAULT_BATTERY.duration_h == 2.0 and DEFAULT_BATTERY.soc_0 == 50.0


@pytest.mark.parametrize("kwargs", [{"power_mw": 0.0}, {"energy_mwh": -1.0}, {"eta_rt": 0.0},
                                    {"eta_rt": 1.1}])
def test_impossible_batteries_are_refused(kwargs):
    with pytest.raises(ValueError):
        replace(DEFAULT_BATTERY, **kwargs)


@pytest.mark.parametrize("battery", [Battery(50.0, 50.0, 0.9), Battery(50.0, 200.0, 0.9), Battery(20.0, 100.0, 0.8)])
def test_lp_respects_each_designs_limits(battery):
    prices = np.repeat(SAMPLE_PRICES, 2)
    c, d, s, _ = m.optimise(prices, m.DT_GB, battery=battery)
    assert np.all(c <= battery.power_mw + TOL) and np.all(d <= battery.power_mw + TOL)
    assert np.all(s >= -TOL) and np.all(s <= battery.energy_mwh + TOL)
    previous = np.r_[battery.soc_0, s[:-1]]                  # starts half full by default
    assert np.allclose(s, m.next_soc(previous, c, d, m.DT_GB, battery), atol=TOL)
    assert s[-1] == pytest.approx(battery.soc_0, abs=TOL)


def test_more_energy_and_efficiency_never_earn_less():
    prices = np.repeat(SAMPLE_PRICES, 2)
    profit = {b: m.optimise(prices, m.DT_GB, soc_start=0.0, soc_end=None, battery=b)[3]
              for b in (Battery(50.0, 50.0, 0.9), Battery(50.0, 100.0, 0.9), Battery(50.0, 200.0, 0.9),
                        Battery(50.0, 100.0, 0.95))}
    values = list(profit.values())
    assert values[0] <= values[1] + TOL <= values[2] + 2 * TOL
    assert values[1] <= values[3] + TOL


@pytest.mark.parametrize("battery", [Battery(50.0, 50.0, 0.9), Battery(50.0, 200.0, 0.9)])
def test_naive_rule_respects_each_design(battery):
    c, d, s, _ = m.naive_schedule(SAMPLE_PRICES, deg_cost=0.0, soc_start=0.0, battery=battery)
    assert np.all(s <= battery.energy_mwh + TOL) and np.all(c <= battery.power_mw)
    if battery.duration_h == 1.0:      # 4 h needs 5 pairs; the 5th does not pay on this day
        assert s.max() == pytest.approx(battery.energy_mwh)
    assert m.naive_schedule(SAMPLE_PRICES, soc_start=0.0, battery=battery)[3] <= \
        m.optimise(SAMPLE_PRICES, soc_start=0.0, soc_end=None, battery=battery)[3] + 1e-6


def test_stored_energy_value_uses_the_designs_efficiency():
    p = 80.0
    b = replace(DEFAULT_BATTERY, eta_rt=0.81)
    assert m.stored_energy_value(np.full(48, p), m.DT_GB, deg_cost=0.0, battery=b) == pytest.approx(0.9 * p)
