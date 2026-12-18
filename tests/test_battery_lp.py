"""Tests for src/battery_lp.py, the command line for single days."""

import numpy as np

import battery_lp


def test_load_prices_ignores_comments_and_blanks(tmp_path):
    f = tmp_path / "prices.csv"
    f.write_text("# header\n10\n\n20.5\n")
    assert np.array_equal(battery_lp.load_prices(f), np.array([10.0, 20.5]))


def test_sample_day_runs_and_saves_its_chart(tmp_path, capsys):
    profit = battery_lp.report(battery_lp.SAMPLE_PRICES, battery_lp.DT, "sample", tmp_path / "day.png")
    assert profit > 0 and (tmp_path / "day.png").stat().st_size > 0
    assert "Optimal profit for the day" in capsys.readouterr().out
