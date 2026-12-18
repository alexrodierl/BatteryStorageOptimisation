"""Tests for src/stacking.py: the bounds and the break-even, on the committed 2025 data."""

from dataclasses import replace

import pytest

import battery_lp as m
import stacking
from finance import KW_PER_MW, capex, load_assumptions, returns


def test_dc_only_revenue_is_full_power_times_positive_prices():
    dc = stacking.reserve_history()
    expected = sum((dc[side].clip(lower=0.0) * m.DEFAULT_BATTERY.power_mw * m.DT_GB).sum()
                   for side in ("low", "high"))
    assert stacking.dc_only_revenue() == pytest.approx(expected)
    assert stacking.dc_only_revenue(0.5) == pytest.approx(0.5 * expected)


def test_dc_only_is_feasible_with_charge_held_at_half():
    # The lower bound needs no headroom rows: holding half charge leaves the energy and the
    # room a full call needs for the reference duration in both directions.
    b = m.DEFAULT_BATTERY
    need_low = m.RESERVE_DURATION_H * b.power_mw / b.eta_d
    need_high = m.RESERVE_DURATION_H * b.eta_c * b.power_mw
    assert need_low <= b.soc_0 and need_high <= b.energy_mwh - b.soc_0


def test_headroom_flag_matches_the_todo():
    try:
        m.reserve_headroom(1, 0.0, m.RESERVE_DURATION_H)
        written = True
    except NotImplementedError:
        written = False
    assert stacking.headroom_available() is written


def test_fixed_revenue_break_even_capex_gives_zero_npv():
    a = load_assumptions()
    revenue = stacking.dc_only_revenue()
    per_kw = stacking.fixed_revenue_break_even_capex(a, revenue)
    scale = per_kw / (capex(a) / (m.DEFAULT_BATTERY.power_mw * KW_PER_MW))
    scaled = replace(a, capex_energy=a.capex_energy * scale, capex_power=a.capex_power * scale)
    assert returns(scaled, revenue)["npv"] == pytest.approx(0.0, abs=1.0)
