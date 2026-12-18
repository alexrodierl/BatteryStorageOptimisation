"""Tests for src/plotting.py: each chart is drawn and saved, and nothing else is touched."""

import numpy as np
import pandas as pd
import pytest

import plotting


def saved(path) -> bool:
    return path.exists() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_save_creates_folders_and_uses_one_resolution(tmp_path):
    fig = plotting.schedule_figure(np.array([1.0, 2.0]), np.zeros(2), np.zeros(2), np.array([50.0, 50.0]),
                                   1.0, "t")
    path = tmp_path / "a" / "b" / "chart.png"
    plotting._save(fig, path)
    assert saved(path)
    width = int.from_bytes(path.read_bytes()[16:20], "big")          # PNG header: pixel width
    assert width == round(fig.get_figwidth() * plotting.DPI)


@pytest.mark.parametrize("name", ["monthly", "sweep", "week", "profits", "npv", "tornado", "break_even",
                                  "markets", "revenue"])
def test_every_chart_is_written(tmp_path, name):
    days = pd.date_range("2025-01-01", periods=60, freq="D")
    week = pd.Series(np.arange(48.0), index=pd.date_range("2025-03-10", periods=48, freq="30min", tz="UTC"))
    rng = np.random.default_rng(0)
    path = tmp_path / f"{name}.png"
    draw = {
        "monthly": lambda: plotting.plot_monthly(
            pd.DataFrame({"lp_profit": 1.0, "naive_profit": 0.5}, index=days), "t", path),
        "sweep": lambda: plotting.plot_degradation_sweep(
            pd.DataFrame({"lp": [3.0, 2.0], "naive": [2.0, 1.0]}, index=[0.0, 10.0]), "t", path),
        "week": lambda: plotting.plot_week(week, {"naive": week + 1}, "t", path),
        "profits": lambda: plotting.plot_profit_histogram(rng.normal(1e6, 1e5, 100), 1e6, 2e6, "t", path,
                                                         2025, (5, 95)),
        "npv": lambda: plotting.plot_npv_histogram({"a": rng.normal(0, 1e6, 100)}, "t", path),
        "tornado": lambda: plotting.plot_tornado(
            pd.DataFrame({"input": ["capex"], "low": ["0.75x"], "high": ["1.25x"],
                          "npv_low": [1e6], "npv_high": [-1e6]}), 0.0, "t", path),
        "break_even": lambda: plotting.plot_break_even(
            pd.DataFrame({"strategy": "forecast", "volatility": [1.0, 2.0],
                          "average_daily_spread": [70.0, 140.0], "break_even_capex": [200.0, 400.0]}),
            390.0, "t", path, 2025),
        "markets": lambda: plotting.plot_markets(
            {"GB": {"monthly": pd.Series(1.0, index=range(1, 13))}},
            {"GB": pd.Series(np.arange(24.0))}, path, 2025),
        "revenue": lambda: plotting.plot_revenue(
            pd.DataFrame({"strategy": ["forecast"], "case": ["stacked"], "dc_price_factor": [1.0],
                          "arbitrage_revenue": [1e6], "dc_revenue": [2e6], "net_revenue": [3e6],
                          "npv": [1e6]}), "t", path),
    }
    draw[name]()
    assert saved(path)


def test_stacked_day_draws_reserve_and_band(tmp_path):
    n = 4
    fig = plotting.schedule_figure(np.arange(n, dtype=float), np.zeros(n), np.zeros(n), np.full(n, 50.0), 0.5,
                                   "t", reserve=(np.full(n, 10.0), np.full(n, 5.0)),
                                   band=(np.full(n, 3.0), np.full(n, 97.0)), start_label="23:00")
    labels = [t.get_text() for t in fig.legends[0].get_texts()]
    assert "DC Low reserved (MW)" in labels and "charge the reserve allows (MWh)" in labels
    plotting._save(fig, tmp_path / "day.png")
    assert saved(tmp_path / "day.png")
