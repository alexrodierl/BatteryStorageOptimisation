"""
Interactive dashboard: one day's schedule, and the investment case for a battery design.

Run from the repository root:  streamlit run app/dashboard.py

The page holds no model logic. It calls the same functions as the scripts in src/:
the LP (optimiser.optimise), a year of forecast-then-optimise trading
(sensitivity.annual_net_revenue) and the cash-flow model (finance.returns). Charts that
take minutes to compute (Monte Carlo, tornado) are read from results/, where
`python src/rebuild.py` writes them.
"""

import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import streamlit as st

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))        # the models are scripts in src/, not an installed package

from battery import DEFAULT_BATTERY, Battery                         # noqa: E402
from data import prices_for_day                                      # noqa: E402
from finance import KW_PER_MW, load_assumptions, returns                        # noqa: E402
from forecast import TEST_YEAR                                       # noqa: E402
from optimiser import DEGRADATION_COST, DT_GB, optimise               # noqa: E402
from plotting import RESULTS, schedule_figure                         # noqa: E402
from sensitivity import STRATEGIES, Scenario, annual_net_revenue, price_history   # noqa: E402

# Slider ranges: (min, max, step). Defaults come from config/assumptions.toml.
POWER_MW = (10.0, 200.0, 5.0)
ENERGY_MWH = (10.0, 800.0, 10.0)
ETA_RT = (0.70, 0.98, 0.01)
DEG_COST = (0.0, 40.0, 1.0)            # GBP per MWh discharged
CAPEX_ENERGY = (50.0, 300.0, 5.0)      # GBP/kWh
STATIC_CHARTS = {
    "Monte Carlo: annual profit over 1,000 simulated years (base design)":
        RESULTS / f"uncertainty_{TEST_YEAR}_histogram.png",
    "NPV distribution (base design)": RESULTS / f"npv_{TEST_YEAR}_histogram.png",
    "Tornado: NPV sensitivity (base design)": RESULTS / f"tornado_{TEST_YEAR}.png",
    "Break-even capex against price spread": RESULTS / f"break_even_{TEST_YEAR}.png",
}


@st.cache_data(show_spinner="Running a year of forecasts and LPs...")
def net_revenue(power: float, energy: float, eta: float, deg_cost: float, strategy: str) -> float:
    """TEST_YEAR net trading revenue for a design; cached, so each design runs once."""
    return annual_net_revenue(Scenario(Battery(power, energy, eta), deg_cost, 1.0, strategy))


def money(x: float) -> str:
    """Millions of GBP for display, e.g. "-£10.40m"."""
    return f"{'-' if x < 0 else ''}£{abs(x) / 1e6:,.2f}m"


def main() -> None:
    """Lay out the page: design sliders, investment metrics, one day, static charts."""
    st.set_page_config(page_title="Battery storage optimisation", layout="wide")
    st.title("When does grid-scale battery storage pay?")
    st.caption(f"GB day-ahead prices, {TEST_YEAR}. Change the design on the left; "
               "every number on the page is recomputed.")

    base = load_assumptions()
    with st.sidebar:
        st.header("Battery design")
        power = st.slider("Power (MW)", *POWER_MW[:2], DEFAULT_BATTERY.power_mw, POWER_MW[2])
        energy = st.slider("Capacity (MWh)", *ENERGY_MWH[:2], DEFAULT_BATTERY.energy_mwh, ENERGY_MWH[2])
        eta = st.slider("Round-trip efficiency", *ETA_RT[:2], DEFAULT_BATTERY.eta_rt, ETA_RT[2])
        deg_cost = st.slider("Wear charge in the LP (GBP/MWh discharged)", *DEG_COST[:2],
                             DEGRADATION_COST, DEG_COST[2])
        st.header("Investment")
        capex_energy = st.slider("Energy capex (GBP/kWh)", *CAPEX_ENERGY[:2], base.capex_energy,
                                 CAPEX_ENERGY[2])
        strategy = st.radio("Revenue from", STRATEGIES,
                            help="'forecast': the LP plans on a regression forecast fitted on the "
                                 "year before and is paid the real prices. 'perfect foresight': "
                                 "it plans on the real prices (an upper bound).")
    battery = Battery(power, energy, eta)
    assumptions = replace(base, capex_energy=capex_energy)

    st.subheader("Investment case")
    revenue = net_revenue(power, energy, eta, deg_cost, strategy)
    r = returns(assumptions, revenue, battery)
    cols = st.columns(5)
    cols[0].metric("Net trading revenue a year", money(r["net_revenue"]))
    cols[1].metric(f"Capex ({r['capex'] / (power * KW_PER_MW):,.0f} GBP/kW)", money(r["capex"]))
    cols[2].metric("NPV", money(r["npv"]))
    cols[3].metric("IRR", "none" if pd.isna(r["irr"]) else f"{r['irr']:.1%}")
    cols[4].metric("Payback", "never" if pd.isna(r["payback_years"]) else f"{r['payback_years']:.1f} years")
    st.caption(f"{base.life}-year life, {base.discount_rate:.0%} real discount rate, power capex "
               f"{base.capex_power:.0f} GBP/kW, fade and augmentation as in config/assumptions.toml. "
               "Revenue is before the LP's wear charge: the finance model counts wear as capacity fade.")

    st.subheader("One day's schedule")
    prices = price_history()
    days = pd.date_range(f"{TEST_YEAR}-01-01", f"{TEST_YEAR}-12-31").date
    day = st.date_input("Date", value=days[171], min_value=days[0], max_value=days[-1])
    try:
        day_prices = prices_for_day(prices, str(day))
    except ValueError as e:
        st.warning(str(e))
        return
    c, d, s, profit = optimise(day_prices, DT_GB, deg_cost, battery=battery)
    title = (f"{day}: {battery.power_mw:.0f} MW / {battery.energy_mwh:.0f} MWh, "
             f"profit after wear {profit:,.0f} GBP (perfect foresight, starts and ends half full)")
    st.pyplot(schedule_figure(day_prices, c, d, s, DT_GB, title, battery.soc_0))

    st.subheader("Uncertainty and sensitivity (base design, from results/)")
    for row in (list(STATIC_CHARTS.items())[:2], list(STATIC_CHARTS.items())[2:]):
        for col, (caption, path) in zip(st.columns(2), row):
            if path.exists():
                col.image(str(path), caption=caption)
            else:
                col.info(f"{path.name} is missing: run `python src/rebuild.py`.")


main()
