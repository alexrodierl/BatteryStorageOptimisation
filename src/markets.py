"""
Stage 7: GB against Spain, 2025, the same battery and the same models.

Run:  python src/markets.py     (downloads Spain's 2025 OMIE files once, then uses the cache)

Spain's day-ahead price is hourly until 30 September 2025 and quarter-hourly after;
data.py puts the whole year on a 15-minute grid (hourly prices repeated, which is
exact), so the LP runs with dt = 0.25 h on every Spanish day. Spanish prices are
converted to GBP at one fixed rate (config/assumptions.toml, markets.eur_to_gbp).

Both markets use the perfect-foresight LP (each day's prices known when it is
planned), which is the like-for-like comparison: the forecast model of Stage 5 is
fitted to GB half-hours and is not used for Spain.

Writes results/markets_2025.png.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from backtest import daily_summary, equivalent_cycles, schedule_year, uplift_pct
from battery import DEFAULT_BATTERY
from battery_lp import DT_GB, RESULTS
from config import CONFIG_PATH, load_section
from data import ES_TZ, GB_TZ, fetch_prices, fetch_prices_es
from finance import capex, evaluate, load_assumptions, trading_year
from forecast import TEST_YEAR
from price_summary import daily_spread

YEAR = TEST_YEAR
DT_ES = 0.25           # hours: Spain's grid in data.py


@dataclass(frozen=True)
class Market:
    """One market's prices with the period length and time zone needed to trade them."""
    name: str
    prices: pd.Series  # GBP/MWh, UTC index
    dt: float          # hours per period
    tz: str            # local time zone that defines a day


def eur_to_gbp(path: Path = CONFIG_PATH) -> float:
    """The assumed GBP per EUR rate from the config."""
    return float(load_section("markets", ["eur_to_gbp"], path)["eur_to_gbp"])


def markets(y: int = YEAR) -> list[Market]:
    """GB and Spain prices for one year, both in GBP/MWh."""
    start, end = f"{y}-01-01", f"{y + 1}-01-01"
    gb = fetch_prices(pd.Timestamp(start, tz=GB_TZ), pd.Timestamp(end, tz=GB_TZ))
    es = fetch_prices_es(start, end) * eur_to_gbp()
    return [Market("GB", gb, DT_GB, GB_TZ), Market("Spain", es, DT_ES, ES_TZ)]


def compare(market: Market) -> dict[str, float]:
    """One year of the LP and the naive rule in one market, and the investment case."""
    lp = schedule_year(market.prices, "lp", dt=market.dt, tz=market.tz)
    naive = schedule_year(market.prices, "naive", dt=market.dt, tz=market.tz)
    lp_daily = daily_summary(market.prices, lp, dt=market.dt)
    naive_daily = daily_summary(market.prices, naive, dt=market.dt)
    trading = trading_year(market.prices, lp, market.dt)
    finance = evaluate(load_assumptions(), trading)
    return {"mean_price": market.prices.mean(),
            "average_daily_spread": daily_spread(market.prices, market.tz).mean(),
            "lp_profit": lp_daily["profit"].sum(), "naive_profit": naive_daily["profit"].sum(),
            "uplift_pct": uplift_pct(lp_daily["profit"].sum(), naive_daily["profit"].sum()),
            "cycles": equivalent_cycles(lp_daily["discharged_mwh"].sum()),
            "idle_days": int(lp_daily["idle"].sum()),
            "net_revenue": trading.net_revenue, "npv": finance["npv"], "irr": finance["irr"],
            "lcos": finance["lcos"], "average_sale_price": finance["average_sale_price"],
            "monthly": lp_daily["profit"].groupby(lp_daily.index.month).sum()}


def hourly_shape(market: Market) -> pd.Series:
    """Average price by local hour of day."""
    local = market.prices.tz_convert(market.tz)
    return local.groupby(local.index.hour).mean()


def plot_markets(results: dict[str, dict], shapes: dict[str, pd.Series], path: Path) -> None:
    """Average daily price shape and monthly LP profit for each market."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4))
    for name, shape in shapes.items():
        left.plot(shape.index, shape.values, marker=".", label=name)
    left.set_xlabel("local hour of day")
    left.set_ylabel("average price (GBP/MWh)")
    left.set_title(f"Average daily price shape, {YEAR}", fontsize=9)
    left.legend(frameon=False)
    x = np.arange(12)
    for i, (name, r) in enumerate(results.items()):
        monthly = r["monthly"].reindex(range(1, 13), fill_value=0.0)
        right.bar(x + (i - 0.5) * 0.4, monthly / 1e3, width=0.4, label=name)
    right.set_xticks(x, [pd.Timestamp(2000, m, 1).strftime("%b") for m in range(1, 13)])
    right.set_ylabel("LP profit (GBP thousand)")
    right.set_title(f"Monthly LP profit, 50 MW / 100 MWh, {YEAR}", fontsize=9)
    right.legend(frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


def main() -> None:
    """Compare GB and Spain; print the table and save the chart."""
    a = load_assumptions()
    ms = markets()
    results = {m.name: compare(m) for m in ms}
    print(f"\n{YEAR}, {DEFAULT_BATTERY.power_mw:.0f} MW / {DEFAULT_BATTERY.energy_mwh:.0f} MWh, "
          f"perfect-foresight LP; Spain converted at {eur_to_gbp():.2f} GBP/EUR; "
          f"capex {capex(a) / 1e6:.1f}m GBP")
    rows = [("mean price (GBP/MWh)", "mean_price", "{:.1f}"),
            ("average daily spread (GBP/MWh)", "average_daily_spread", "{:.1f}"),
            ("LP profit after wear (GBP)", "lp_profit", "{:,.0f}"),
            ("naive rule profit (GBP)", "naive_profit", "{:,.0f}"),
            ("LP uplift over naive", "uplift_pct", "{:.1f} %"),
            ("equivalent full cycles", "cycles", "{:.0f}"),
            ("net trading revenue (GBP)", "net_revenue", "{:,.0f}"),
            ("NPV (GBP)", "npv", "{:,.0f}"),
            ("IRR", "irr", "{:.1%}"),
            ("LCOS (GBP/MWh)", "lcos", "{:.1f}"),
            ("average sale price (GBP/MWh)", "average_sale_price", "{:.1f}"),
            ("idle days (missing prices)", "idle_days", "{:.0f}")]
    print(f"  {'':<32}" + "".join(f"{name:>14}" for name in results))
    for label, key, fmt in rows:
        print(f"  {label:<32}" + "".join(f"{fmt.format(r[key]):>14}" for r in results.values()))
    plot_markets(results, {m.name: hourly_shape(m) for m in ms}, RESULTS / f"markets_{YEAR}.png")


if __name__ == "__main__":
    main()
