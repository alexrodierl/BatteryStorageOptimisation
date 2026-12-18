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


def base_case() -> dict[str, float]:
    """The finance model's own result for the base design, forecast strategy."""
    from finance import load_assumptions, returns
    from sensitivity import Scenario, annual_net_revenue
    return returns(load_assumptions(), annual_net_revenue(Scenario()))


def capex_label(r: dict[str, float]) -> str:
    return f"Capex ({r['capex'] / 50_000:,.0f} GBP/kW)"


def test_base_design_reproduces_the_finance_results(app):
    assert not app.exception
    m, r = metrics(app), base_case()
    assert m[capex_label(r)] == f"£{r['capex'] / 1e6:,.2f}m"
    assert millions(m["NPV"]) == pytest.approx(r["npv"] / 1e6, abs=0.005)
    assert m["IRR"] == f"{r['irr']:.1%}"


def test_cheaper_capex_raises_npv_by_the_saving(app):
    # 50 GBP/kWh less saves 5m on 100 MWh, plus the O&M and augmentation tied to it.
    r = base_case()
    capex = next(s for s in app.slider if s.label.startswith("Energy capex"))
    capex.set_value(capex.value - 50.0).run()
    m = metrics(app)
    assert m[f"Capex ({(r['capex'] - 5e6) / 50_000:,.0f} GBP/kW)"] == f"£{(r['capex'] - 5e6) / 1e6:,.2f}m"
    assert millions(m["NPV"]) > r["npv"] / 1e6 + 5.0


def test_a_day_with_missing_prices_warns_instead_of_failing(app):
    app.date_input[0].set_value("2025-06-28").run()
    assert not app.exception
    assert "missing half-hours" in app.warning[0].value


def test_stacked_case_reproduces_the_stacked_finance_and_draws_the_headroom(app):
    from finance import load_assumptions, returns
    from sensitivity import Scenario, annual_net_revenue
    a = load_assumptions()
    capex = next(s for s in app.slider if s.label.startswith("Energy capex"))
    capex.set_value(a.capex_energy)                  # an earlier test moved it
    app.date_input[0].set_value("2025-06-21").run()
    revenue = next(r for r in app.radio if r.label == "Revenue")
    revenue.set_value("arbitrage + Dynamic Containment").run()
    assert not app.exception
    r = returns(a, annual_net_revenue(Scenario(reserve_factor=1.0)))
    assert millions(metrics(app)["NPV"]) == pytest.approx(r["npv"] / 1e6, abs=0.005)
    assert any("the state of charge the reserve allows" in c.value for c in app.caption)
    assert any("DC availability" in c.value for c in app.caption)
