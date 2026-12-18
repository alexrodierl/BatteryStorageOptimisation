"""Tests for app/dashboard.py, run headless with Streamlit's AppTest."""

from pathlib import Path

import pytest

testing = pytest.importorskip("streamlit.testing.v1")

DASHBOARD = Path(__file__).resolve().parent.parent / "app" / "dashboard.py"
TIMEOUT = 120      # seconds: the first run computes a year of forecasts and LPs


@pytest.fixture(scope="module")
def app():
    return testing.AppTest.from_file(str(DASHBOARD), default_timeout=TIMEOUT).run()


def metrics(app) -> dict[str, str]:
    return {m.label: m.value for m in app.metric}


def millions(text: str) -> float:
    """Parse the dashboard's money format, e.g. "-£10.40m" -> -10.4."""
    return float(text.replace("£", "").rstrip("m"))


def test_base_design_reproduces_the_finance_results(app):
    assert not app.exception
    m = metrics(app)
    assert m["Capex (400 GBP/kW)"] == "£20.00m" and m["NPV"] == "-£10.40m" and m["IRR"] == "-2.3%"


def test_cheaper_capex_raises_npv_by_the_saving(app):
    # 140 -> 90 GBP/kWh saves 5m on 100 MWh, plus the O&M and augmentation tied to it.
    capex = next(s for s in app.slider if s.label.startswith("Energy capex"))
    capex.set_value(90.0).run()
    m = metrics(app)
    assert m["Capex (300 GBP/kW)"] == "£15.00m"
    assert millions(m["NPV"]) > millions("-£10.40m") + 5.0


def test_a_day_with_missing_prices_warns_instead_of_failing(app):
    app.date_input[0].set_value("2025-06-28").run()
    assert not app.exception
    assert "missing half-hours" in app.warning[0].value
