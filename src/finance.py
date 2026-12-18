"""
Stage 6: is the battery a worthwhile investment?

Run:  python src/finance.py     (2025 revenue from the Stage 5 forecast strategy)

Cash flows, in real GBP (no inflation; the discount rate is real):
    year 0:            -capex,   capex = capex_energy * E + capex_power * P
    years 1 .. life:   revenue_y - fixed_om - augmentation_y
where revenue_y = net revenue * capacity_y, and net revenue is arbitrage (sales -
purchases) plus any frequency-response availability payments (TradingYear). capacity_y is the usable share of
nameplate energy at the start of year y: it fades by capacity_fade a year and is
restored to 1 by augmentation, which costs augmentation_cost * capex_energy per kWh
restored. Revenue scales with capacity because a 2-hour battery's arbitrage is limited
by its energy (an approximation: a faded battery would re-optimise).

Wear in the LP versus here. The LP charges DEGRADATION_COST per MWh discharged so that
it does not cycle for pennies; that is a shadow cost for dispatch. The real cost of
wear is capacity fade and augmentation, modelled explicitly here, so revenue is taken
*before* the LP's wear charge (sales - purchases) to avoid counting wear twice.

Measures:
    NPV      sum_y CF_y / (1 + r)^y
    IRR      the r at which NPV = 0 (brentq)
    payback  first time the undiscounted cumulative cash flow reaches 0 (interpolated)
    LCOS     levelised cost of storage, GBP per MWh discharged:
             [capex + sum_y PV(fixed_om + augmentation_y + charging_cost_y)] / sum_y PV(MWh discharged_y)
             compare it with the average price the battery sells at.
"""

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from battery import DEFAULT_BATTERY, Battery
from battery_lp import DEGRADATION_COST, DT_GB, RESULTS, reserve_revenue, schedule_profit
from config import CONFIG_PATH, load_section
from data import fetch_prices
from forecast import TEST_YEAR, TRAIN_YEAR, year
from uncertainty import N_YEARS, PERFECT, plans, simulate_profits, value_of_information

KW_PER_MW = 1000.0
KWH_PER_MWH = 1000.0
IRR_BRACKET = (-0.99, 1.0)     # search range for the IRR, per year
NPV_PATHS = 10_000             # revenue paths for the NPV distribution
SEED = 2026


@dataclass(frozen=True)
class FinanceAssumptions:
    """Investment assumptions; units and sources are in config/assumptions.toml."""
    capex_energy: float          # GBP/kWh
    capex_power: float           # GBP/kW
    fixed_om: float              # fraction of capex per year
    capacity_fade: float         # fraction of nameplate energy lost per year
    augmentation_year: int       # year in which nameplate energy is restored
    augmentation_cost: float     # fraction of capex_energy per kWh restored
    life: int                    # years
    discount_rate: float         # real, per year


def load_assumptions(path: Path = CONFIG_PATH) -> FinanceAssumptions:
    """Read the [finance] values from the config (units and sources stay in the file)."""
    return FinanceAssumptions(**load_section("finance", (f.name for f in fields(FinanceAssumptions)), path))


@dataclass(frozen=True)
class TradingYear:
    """One year of trading: money and energy across the meter, and reserve payments."""
    sales: float                 # GBP received for energy discharged
    purchases: float             # GBP paid for energy charged
    discharged_mwh: float
    charged_mwh: float
    reserve_revenue: float = 0.0  # GBP of frequency-response availability payments

    @property
    def arbitrage_revenue(self) -> float:
        """Sales minus purchases, before the LP's wear charge."""
        return self.sales - self.purchases

    @property
    def net_revenue(self) -> float:
        """Arbitrage plus availability payments: the revenue the cash flows use."""
        return self.arbitrage_revenue + self.reserve_revenue


def trading_year(prices: pd.Series, schedule: pd.DataFrame, dt: float = DT_GB,
                 reserve_prices: pd.DataFrame | None = None) -> TradingYear:
    """
    Settle a schedule: sales and purchases with schedule_profit(), and, if
    reserve_prices (columns "low", "high" in GBP per MW per hour) are given, the
    availability payments for its reserved power with reserve_revenue().
    """
    p = prices.reindex(schedule.index).fillna(0.0).to_numpy()    # idle periods trade nothing
    c = schedule["charge_mw"].to_numpy()
    d = schedule["discharge_mw"].to_numpy()
    zero = np.zeros_like(c)
    reserve = 0.0
    if reserve_prices is not None:
        paid = reserve_prices.reindex(schedule.index).fillna(0.0)
        reserve = (reserve_revenue(paid["low"].to_numpy(), schedule["reserve_low_mw"].to_numpy(), dt)
                   + reserve_revenue(paid["high"].to_numpy(), schedule["reserve_high_mw"].to_numpy(), dt))
    return TradingYear(sales=schedule_profit(p, zero, d, dt, deg_cost=0.0),
                       purchases=-schedule_profit(p, c, zero, dt, deg_cost=0.0),
                       discharged_mwh=float(d.sum() * dt), charged_mwh=float(c.sum() * dt),
                       reserve_revenue=reserve)


# ---------------------------------------------------------------------------
# Cash flows
# ---------------------------------------------------------------------------
def capex(a: FinanceAssumptions, battery: Battery = DEFAULT_BATTERY) -> float:
    """Up-front cost, GBP: energy part plus power part."""
    return (a.capex_energy * battery.energy_mwh * KWH_PER_MWH
            + a.capex_power * battery.power_mw * KW_PER_MW)


def capacity_profile(a: FinanceAssumptions) -> np.ndarray:
    """Usable share of nameplate energy at the start of years 1..life."""
    years_since_new = np.arange(a.life)
    if 1 <= a.augmentation_year <= a.life:
        after = years_since_new >= a.augmentation_year - 1
        years_since_new = np.where(after, years_since_new - (a.augmentation_year - 1), years_since_new)
    return (1.0 - a.capacity_fade) ** years_since_new


def augmentation_costs(a: FinanceAssumptions, battery: Battery = DEFAULT_BATTERY) -> np.ndarray:
    """GBP spent in each of years 1..life restoring faded capacity."""
    costs = np.zeros(a.life)
    if 1 <= a.augmentation_year <= a.life:
        y = a.augmentation_year - 1
        lost = 1.0 - (1.0 - a.capacity_fade) ** y              # share faded by then
        costs[y] = lost * battery.energy_mwh * KWH_PER_MWH * a.capex_energy * a.augmentation_cost
    return costs


def cash_flows(a: FinanceAssumptions, net_revenue: float | np.ndarray,
               battery: Battery = DEFAULT_BATTERY) -> np.ndarray:
    """
    Cash flow in years 0..life. net_revenue is the year-1 net trading revenue of a new
    battery: one number for every year, or an array of `life` numbers (one per year).
    """
    revenue = np.broadcast_to(np.asarray(net_revenue, dtype=float), (a.life,))
    k = capex(a, battery)
    operating = revenue * capacity_profile(a) - a.fixed_om * k - augmentation_costs(a, battery)
    return np.concatenate([[-k], operating])


def discount_factors(rate: float, n_years: int) -> np.ndarray:
    """1 / (1 + r)^y for y = 0..n_years."""
    return (1.0 + rate) ** -np.arange(n_years + 1)


def npv(rate: float, flows: np.ndarray) -> float:
    """Net present value of cash flows in years 0, 1, 2, ..."""
    return float(np.dot(flows, discount_factors(rate, len(flows) - 1)))


def irr(flows: np.ndarray) -> float:
    """The discount rate at which NPV = 0; NaN if there is none in IRR_BRACKET."""
    lo, hi = IRR_BRACKET
    if np.sign(npv(lo, flows)) == np.sign(npv(hi, flows)):
        return float("nan")
    return float(brentq(npv, lo, hi, args=(flows,)))


def payback_years(flows: np.ndarray) -> float:
    """Years until the undiscounted cumulative cash flow reaches zero; NaN if never."""
    cumulative = np.cumsum(flows)
    if cumulative[-1] < 0:
        return float("nan")
    y = int(np.argmax(cumulative >= 0))
    if y == 0:
        return 0.0
    return float(y - 1 + -cumulative[y - 1] / flows[y])      # part-way through year y


def lcos(a: FinanceAssumptions, trading: TradingYear, battery: Battery = DEFAULT_BATTERY) -> float:
    """Levelised cost of storage, GBP per MWh discharged (charging energy counted as a cost)."""
    k = capex(a, battery)
    capacity = capacity_profile(a)
    pv = discount_factors(a.discount_rate, a.life)[1:]
    costs = a.fixed_om * k + augmentation_costs(a, battery) + trading.purchases * capacity
    energy = trading.discharged_mwh * capacity
    return float((k + np.dot(costs, pv)) / np.dot(energy, pv))


def returns(a: FinanceAssumptions, net_revenue: float,
            battery: Battery = DEFAULT_BATTERY) -> dict[str, float]:
    """Capex, NPV, IRR and payback for one year's net revenue repeated over the life."""
    flows = cash_flows(a, net_revenue, battery)
    return {"capex": capex(a, battery), "net_revenue": net_revenue,
            "npv": npv(a.discount_rate, flows), "irr": irr(flows),
            "payback_years": payback_years(flows)}


def evaluate(a: FinanceAssumptions, trading: TradingYear,
             battery: Battery = DEFAULT_BATTERY) -> dict[str, float]:
    """`returns` plus LCOS and the average sale price, from a full year of trading."""
    return {**returns(a, trading.net_revenue, battery), "lcos": lcos(a, trading, battery),
            "average_sale_price": trading.sales / trading.discharged_mwh}


# ---------------------------------------------------------------------------
# NPV under uncertainty
# ---------------------------------------------------------------------------
def npv_distribution(a: FinanceAssumptions, annual_revenues: np.ndarray, persistent: bool,
                     n_paths: int = NPV_PATHS, seed: int = SEED) -> np.ndarray:
    """
    NPVs of revenue paths built from simulated annual revenues.

    persistent=False: each year of a path is an independent draw (good and bad years
                      average out over the life).
    persistent=True:  one draw is repeated for the whole life (a lasting shift in
                      market conditions; the cautious view).
    """
    rng = np.random.default_rng(seed)
    shape = (n_paths, 1) if persistent else (n_paths, a.life)
    draws = rng.choice(annual_revenues, size=shape)
    factors = discount_factors(a.discount_rate, a.life)
    flows = np.stack([cash_flows(a, np.broadcast_to(row, (a.life,))) for row in draws])
    return flows @ factors


def plot_npv_histogram(npvs: dict[str, np.ndarray], title: str, path: Path) -> None:
    """Overlaid NPV histograms, one per view of revenue risk, with NPV = 0 marked."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4))
    for name, values in npvs.items():
        ax.hist(values / 1e6, bins=60, alpha=0.6,
                label=f"{name}: P(NPV > 0) = {np.mean(values > 0):.1%}")
    ax.axvline(0.0, color="black", lw=1)
    ax.set_xlabel("NPV (GBP million, real)")
    ax.set_ylabel("revenue paths")
    ax.set_title(title, fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


def main() -> None:
    """Print the investment case for each revenue strategy and P(NPV > 0); save the histogram."""
    a = load_assumptions()
    history = fetch_prices(f"{TRAIN_YEAR}-01-01", f"{TEST_YEAR + 1}-01-01")
    prices = year(history, TEST_YEAR)
    forecasts = plans(history)
    _, schedules = value_of_information(prices, forecasts)

    b = DEFAULT_BATTERY
    print(f"\nGB {b.power_mw:.0f} MW / {b.energy_mwh:.0f} MWh, {a.life}-year life, real discount rate "
          f"{a.discount_rate:.0%}, capex {capex(a) / 1e6:.1f}m GBP "
          f"({capex(a) / (b.power_mw * KW_PER_MW):.0f} GBP/kW)")
    print(f"  {'revenue from':<22} {'net revenue':>12} {'NPV':>12} {'IRR':>7} {'payback':>8} "
          f"{'LCOS':>7} {'avg sale':>9}")
    results = {}
    for name in ("regression forecast", PERFECT):
        r = evaluate(a, trading_year(prices, schedules[name]))
        results[name] = r
        payback = "never" if np.isnan(r["payback_years"]) else f"{r['payback_years']:.1f}y"
        print(f"  {name:<22} {r['net_revenue']:>12,.0f} {r['npv']:>12,.0f} {r['irr']:>7.1%} "
              f"{payback:>8} {r['lcos']:>7.1f} {r['average_sale_price']:>9.1f}")

    # Monte Carlo: Stage 5 simulated years, profit after the LP's wear charge, made gross.
    plan = forecasts["regression forecast"]
    schedule = schedules["regression forecast"]
    trading = trading_year(prices, schedule)
    simulated = (simulate_profits(plan, schedule, prices - plan)
                 + DEGRADATION_COST * trading.discharged_mwh)
    npvs = {"independent years": npv_distribution(a, simulated, persistent=False),
            "one year repeated": npv_distribution(a, simulated, persistent=True)}
    print(f"\nNPV over {NPV_PATHS:,} revenue paths from {N_YEARS:,} simulated years")
    for name, values in npvs.items():
        lo, hi = np.percentile(values, (5, 95))
        print(f"  {name:<18} mean {values.mean():>12,.0f}   P5 {lo:>12,.0f}   P95 {hi:>12,.0f}"
              f"   P(NPV > 0) {np.mean(values > 0):.1%}")
    plot_npv_histogram(npvs, f"GB {TEST_YEAR} revenue (LP on regression forecast): NPV distribution",
                       RESULTS / f"npv_{TEST_YEAR}_histogram.png")


if __name__ == "__main__":
    main()
