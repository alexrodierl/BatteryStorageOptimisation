"""
Stage 7: how sensitive is the investment case, and when does storage pay?

Run:  python src/sensitivity.py     (GB 2025, revenue from the LP planned on the forecast)

1. Tornado. NPV with each input moved to a low and a high value, the others at base.
   Capex and the discount rate only change the cash flows; efficiency, the LP's wear
   charge, duration and price volatility change the schedule, so the whole Stage 5
   pipeline (fit the forecast, plan on it, settle at real prices) is re-run.

2. Break-evens. NPV is linear in capex (capex, fixed O&M and augmentation all scale
   with it), so the break-even capex solves NPV = 0 exactly. For prices, volatility is
   scaled about each day's mean,
       p'_t = m_D + f * (p_t - m_D),      m_D = mean price of GB day D,
   which keeps every day's average price and multiplies every daily spread
   (max - min) by f. The break-even f* solves NPV(f) = 0 and gives the break-even
   average daily spread f* x (2025 average spread).

3. The inputs that are still guesses (status "guess" in config/assumptions.toml), each
   moved by GUESS_CHANGE either way, for arbitrage only and stacked, both strategies.
   A round-trip efficiency 25 % higher than 90 % is impossible, so for efficiency the
   change is applied to the losses (1 - eta_rt) instead.

Writes results/tornado_2025.png, results/break_even_2025.png, results/sensitivity_2025.csv
and results/guesses_2025.csv.
"""

from dataclasses import dataclass, replace
from functools import lru_cache

import pandas as pd
from scipy.optimize import brentq

from backtest import schedule_year
from battery import DEFAULT_BATTERY, Battery
from data import fetch_dc_prices, fetch_prices
from finance import (FinanceAssumptions, TradingYear, capex, cash_flows, load_assumptions, npv,
                     trading_year)
from forecast import TEST_YEAR, lagged, local_dates, year
from optimiser import DEGRADATION_COST
from plotting import RESULTS, plot_break_even, plot_tornado
from price_summary import daily_spread
from uncertainty import plans

STRATEGIES = ("forecast", "perfect foresight")
CAPEX_RANGE = (0.75, 1.25)               # x base capex (BNEF regional spread is wider)
DISCOUNT_RANGE = (0.073, 0.106)          # real discount rate: CEPA 2025 range for lithium BESS
EFFICIENCY_RANGE = (0.85, 0.95)          # round trip
WEAR_RANGE = (5.0, 30.0)                 # LP wear charge, GBP/MWh discharged (30: whole cell cost over cycle life)
DURATIONS_H = (1.0, 4.0)                 # hours at the base power
VOLATILITY_RANGE = (0.75, 1.25)          # x every daily spread
VOLATILITY_GRID = (0.75, 1.0, 1.5, 2.0, 2.5, 3.0)
VOLATILITY_SEARCH = (0.25, 6.0)          # bracket for the break-even spread factor
GUESS_CHANGE = 0.25                      # +/- fraction applied to each input that is still a guess
CASES = {"arbitrage only": 0.0, "stacked": 1.0}   # reserve_factor of each revenue case


@dataclass(frozen=True)
class Scenario:
    """
    Everything that changes the battery's schedule (and so its revenue).

    reserve_factor scales the year's Dynamic Containment prices: 0 is arbitrage only
    (the Stage 5 to 7 case), 1 stacks DC at that year's prices, 0.5 at half of them.
    headroom=False drops the reserve's state-of-charge rows (an upper bound; see Reserve).
    year is the traded year; the forecast is fitted on the year before it.
    """
    battery: Battery = DEFAULT_BATTERY
    deg_cost: float = DEGRADATION_COST
    volatility: float = 1.0
    strategy: str = "forecast"
    reserve_factor: float = 0.0
    headroom: bool = True
    year: int = TEST_YEAR


def scale_volatility(prices: pd.Series, factor: float) -> pd.Series:
    """p' = daily mean + factor * (p - daily mean), by GB calendar day."""
    days = local_dates(prices.index)
    mean = prices.groupby(days).transform("mean")
    return mean + factor * (prices - mean)


@lru_cache(maxsize=None)
def price_history(test_year: int = TEST_YEAR) -> pd.Series:
    """GB prices for test_year and the year before it (to fit the forecast), read once (cache in data/)."""
    return fetch_prices(f"{test_year - 1}-01-01", f"{test_year + 1}-01-01")


@lru_cache(maxsize=None)
def reserve_history(test_year: int = TEST_YEAR) -> pd.DataFrame:
    """test_year Dynamic Containment prices on the half-hour grid of its EFA days (cache in data/)."""
    return fetch_dc_prices(f"{test_year}-01-01", f"{test_year + 1}-01-01", efa=True)


def reserve_plan(reserve: pd.DataFrame, strategy: str) -> pd.DataFrame:
    """
    The DC prices the LP plans on. Perfect foresight: the clearing prices. Forecast:
    yesterday's price for the same half-hour (persistence), which is known when day D
    is planned; the block boundaries are fixed in advance and kept. A price with no
    yesterday (1 January) plans as 0.
    """
    if strategy == "perfect foresight":
        return reserve
    return reserve.assign(**{side: lagged(reserve[side], days=1, horizon=1) for side in ("low", "high")})


def annual_trading(scenario: Scenario, history: pd.Series | None = None) -> TradingYear:
    """
    Trading in scenario.year, settled at the real prices. With the "forecast" strategy
    the regression is refitted on the scaled prices of the year before and the LP plans
    on it; "perfect foresight" plans on the real prices. With reserve_factor > 0 the LP
    also stacks Dynamic Containment (prices scaled by the factor; see reserve_plan()).
    """
    if scenario.strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {scenario.strategy!r}")
    y = scenario.year
    history = scale_volatility(price_history(y) if history is None else history, scenario.volatility)
    stacked = scenario.reserve_factor > 0         # stacking runs on EFA days (23:00 to 23:00)
    prices = year(history, y, efa=stacked)
    plan = (plans(history, efa=stacked, test_year=y)["regression forecast"]
            if scenario.strategy == "forecast" else None)
    reserve = offer = None
    if scenario.reserve_factor > 0:
        dc = reserve_history(y)
        reserve = dc.assign(low=dc["low"] * scenario.reserve_factor,
                            high=dc["high"] * scenario.reserve_factor)
        offer = reserve_plan(reserve, scenario.strategy)
    schedule = schedule_year(prices, "lp", scenario.deg_cost, plan_prices=plan,
                             battery=scenario.battery, reserve_plan=offer,
                             headroom=scenario.headroom)
    return trading_year(prices, schedule, reserve_prices=reserve)


def annual_net_revenue(scenario: Scenario, history: pd.Series | None = None) -> float:
    """Net revenue in scenario.year (arbitrage sales - purchases, plus any reserve payments), GBP."""
    return annual_trading(scenario, history).net_revenue


_trading = lru_cache(maxsize=None)(annual_trading)        # runs on the cached history only


def _revenue(scenario: Scenario) -> float:
    return _trading(scenario).net_revenue


def project_npv(a: FinanceAssumptions, scenario: Scenario = Scenario()) -> float:
    """NPV of the base finance case with the revenue of `scenario`."""
    return npv(a.discount_rate, cash_flows(a, _revenue(scenario), scenario.battery))


def tornado(a: FinanceAssumptions) -> pd.DataFrame:
    """NPV at the low and high value of each input; sorted by swing, largest first."""
    base_battery = DEFAULT_BATTERY
    cases = {
        "capex": (f"{CAPEX_RANGE[0]:.0%} of base", f"{CAPEX_RANGE[1]:.0%} of base",
                  (replace(a, capex_energy=a.capex_energy * CAPEX_RANGE[0],
                           capex_power=a.capex_power * CAPEX_RANGE[0]), Scenario()),
                  (replace(a, capex_energy=a.capex_energy * CAPEX_RANGE[1],
                           capex_power=a.capex_power * CAPEX_RANGE[1]), Scenario())),
        "discount rate": (f"{DISCOUNT_RANGE[0]:.0%}", f"{DISCOUNT_RANGE[1]:.0%}",
                          (replace(a, discount_rate=DISCOUNT_RANGE[0]), Scenario()),
                          (replace(a, discount_rate=DISCOUNT_RANGE[1]), Scenario())),
        "round-trip efficiency": tuple(f"{e:.0%}" for e in EFFICIENCY_RANGE) + tuple(
            (a, Scenario(battery=replace(base_battery, eta_rt=e))) for e in EFFICIENCY_RANGE),
        "LP wear charge": tuple(f"{k:.0f} GBP/MWh" for k in WEAR_RANGE) + tuple(
            (a, Scenario(deg_cost=k)) for k in WEAR_RANGE),
        "duration": tuple(f"{h:.0f} h" for h in DURATIONS_H) + tuple(
            (a, Scenario(battery=replace(base_battery, energy_mwh=base_battery.power_mw * h)))
            for h in DURATIONS_H),
        "price volatility": tuple(f"x{f:.2f} spreads" for f in VOLATILITY_RANGE) + tuple(
            (a, Scenario(volatility=f)) for f in VOLATILITY_RANGE),
    }
    rows = []
    for name, (low_label, high_label, low, high) in cases.items():
        rows.append({"input": name, "low": low_label, "high": high_label,
                     "npv_low": project_npv(*low), "npv_high": project_npv(*high)})
    out = pd.DataFrame(rows)
    out["swing"] = (out["npv_high"] - out["npv_low"]).abs()
    return out.sort_values("swing", ascending=False).reset_index(drop=True)


def guess_table(a: FinanceAssumptions, change: float = GUESS_CHANGE) -> pd.DataFrame:
    """
    NPV with each input that is still a guess moved by -change and +change, for every
    revenue case and strategy. Fixed O&M changes the cash flows only; the design and
    efficiency change the schedule, so the LP is re-run. Design size moves power and
    energy together (same duration); energy alone moves the duration.
    """
    b = DEFAULT_BATTERY
    variants = {
        "fixed O&M": lambda f: (replace(a, fixed_om=a.fixed_om * f), b),
        "round-trip losses": lambda f: (a, replace(b, eta_rt=1.0 - (1.0 - b.eta_rt) * f)),
        "design size (power and energy)": lambda f: (a, replace(b, power_mw=b.power_mw * f,
                                                                 energy_mwh=b.energy_mwh * f)),
        "energy at fixed power": lambda f: (a, replace(b, energy_mwh=b.energy_mwh * f)),
    }
    rows = []
    for name, vary in variants.items():
        for case, factor in CASES.items():
            for strategy in STRATEGIES:
                base = Scenario(strategy=strategy, reserve_factor=factor)
                npvs = []
                for f in (1.0 - change, 1.0 + change):
                    a_f, b_f = vary(f)
                    npvs.append(project_npv(a_f, replace(base, battery=b_f)))
                rows.append({"input": name, "case": case, "strategy": strategy,
                             "npv_base": project_npv(a, base), "npv_low": npvs[0], "npv_high": npvs[1]})
    return pd.DataFrame(rows)


def break_even_capex(a: FinanceAssumptions, scenario: Scenario = Scenario()) -> float:
    """Total capex per kW at which NPV = 0 (energy and power parts scaled together)."""
    def at(scale: float) -> float:
        scaled = replace(a, capex_energy=a.capex_energy * scale, capex_power=a.capex_power * scale)
        return project_npv(scaled, scenario)
    scale = brentq(at, 0.0, 10.0)
    return scale * capex(a, scenario.battery) / (scenario.battery.power_mw * 1000.0)


def break_even_volatility(a: FinanceAssumptions, scenario: Scenario = Scenario()) -> float:
    """
    Spread factor f* at which the scenario's NPV = 0 (spreads scaled, DC prices not).
    Searched above 1 if NPV < 0 at the year's own spreads, below 1 if not; NaN if NPV
    does not change sign inside VOLATILITY_SEARCH.
    """
    def at(f: float) -> float:
        return project_npv(a, replace(scenario, volatility=f))
    lo, hi = VOLATILITY_SEARCH
    lo, hi = (1.0, hi) if at(1.0) < 0 else (lo, 1.0)
    if at(lo) >= 0 or at(hi) < 0:
        return float("nan")
    return float(brentq(at, lo, hi, xtol=1e-3))


def main() -> None:
    """Tornado, break-even capex and spread for both strategies; print and save."""
    a = load_assumptions()
    base = project_npv(a)
    spread = daily_spread(year(price_history(), TEST_YEAR)).mean()
    base_kw = capex(a) / (DEFAULT_BATTERY.power_mw * 1000.0)
    print(f"\nGB {TEST_YEAR}, base NPV {base:,.0f} GBP; average daily spread {spread:.1f} GBP/MWh")

    table = tornado(a)
    print("\nTornado (NPV, GBP)")
    for _, r in table.iterrows():
        print(f"  {r['input']:<22} {r['low']:>16} {r['npv_low']:>13,.0f}   "
              f"{r['high']:>16} {r['npv_high']:>13,.0f}   swing {r['swing']:>12,.0f}")
    plot_tornado(table, base, f"GB {TEST_YEAR}: NPV sensitivity (LP planned on the forecast)",
                 RESULTS / f"tornado_{TEST_YEAR}.png")

    print("\nBreak-evens")
    rows = []
    for strategy in STRATEGIES:
        for f in VOLATILITY_GRID:
            s = Scenario(volatility=f, strategy=strategy)
            rows.append({"strategy": strategy, "volatility": f, "average_daily_spread": f * spread,
                         "net_revenue": _revenue(s), "npv": project_npv(a, s),
                         "break_even_capex": break_even_capex(a, s)})
        f_star = break_even_volatility(a, Scenario(strategy=strategy))
        print(f"  {strategy:<18} break-even capex at {TEST_YEAR} spreads "
              f"{break_even_capex(a, Scenario(strategy=strategy)):>6.0f} GBP/kW (base {base_kw:.0f});  "
              f"break-even average daily spread {f_star * spread:>6.1f} GBP/MWh (x{f_star:.2f})")
    curve = pd.DataFrame(rows)
    print(curve.to_string(index=False, float_format=lambda x: f"{x:,.1f}"))
    plot_break_even(curve, base_kw, f"Break-even capex against daily spread (GB {TEST_YEAR} price shape)",
                    RESULTS / f"break_even_{TEST_YEAR}.png", TEST_YEAR)

    guesses = guess_table(a)
    print(f"\nInputs that are still guesses, each moved by {GUESS_CHANGE:.0%} (NPV, GBP; "
          "efficiency: the losses 1 - eta_rt moved)")
    print(f"  {'input':<32} {'case':<16} {'strategy':<18} {'-' + format(GUESS_CHANGE, '.0%'):>12} "
          f"{'base':>12} {'+' + format(GUESS_CHANGE, '.0%'):>12}")
    for _, r in guesses.iterrows():
        print(f"  {r['input']:<32} {r['case']:<16} {r['strategy']:<18} {r['npv_low']:>12,.0f} "
              f"{r['npv_base']:>12,.0f} {r['npv_high']:>12,.0f}")
    guesses.to_csv(RESULTS / f"guesses_{TEST_YEAR}.csv", index=False, float_format="%.2f")

    csv = RESULTS / f"sensitivity_{TEST_YEAR}.csv"
    pd.concat([table.assign(table="tornado"), curve.assign(table="break_even")]).to_csv(
        csv, index=False, float_format="%.2f")
    print(f"Results saved to {csv}")


if __name__ == "__main__":
    main()
