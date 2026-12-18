"""
Stage 7: GB against Spain, 2025, the same battery and the same models.

Run:  python src/markets.py     (downloads Spain's 2025 OMIE files once, then uses the cache)

Spain's day-ahead price is hourly until 30 September 2025 and quarter-hourly after;
data.py puts the whole year on a 15-minute grid (hourly prices repeated, which is
exact), so the LP runs with dt = 0.25 h on every Spanish day. Spanish prices are
converted to GBP at one fixed rate (config/assumptions.toml, markets.eur_to_gbp).

Each market is run two ways: the perfect-foresight LP (each day's prices known
when it is planned) and the LP planned on the Stage 5 regression forecast, fitted on
the market's own TRAIN_YEAR prices and paid the real prices (Stage 9). forecast.py
takes the time zone and period length, so Spain uses the same model on quarter-hours.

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
from forecast import REFIT_WINDOW_DAYS, TEST_YEAR, TRAIN_YEAR, mae, rolling_forecast, year
from price_summary import daily_spread
from uncertainty import plans

YEAR = TEST_YEAR
DT_ES = 0.25           # hours: Spain's grid in data.py


@dataclass(frozen=True)
class Market:
    """One market's prices with the period length and time zone needed to trade them."""
    name: str
    history: pd.Series  # GBP/MWh, UTC index: TRAIN_YEAR (to fit the forecast) and YEAR
    dt: float           # hours per period
    tz: str             # local time zone that defines a day

    @property
    def prices(self) -> pd.Series:
        """The traded year, YEAR."""
        return year(self.history, YEAR, self.tz)


def eur_to_gbp(path: Path = CONFIG_PATH) -> float:
    """The assumed GBP per EUR rate from the config."""
    return float(load_section("markets", ["eur_to_gbp"], path)["eur_to_gbp"])


def markets(y: int = YEAR) -> list[Market]:
    """GB and Spain prices for TRAIN_YEAR to y, both in GBP/MWh."""
    start, end = f"{TRAIN_YEAR}-01-01", f"{y + 1}-01-01"
    gb = fetch_prices(pd.Timestamp(start, tz=GB_TZ), pd.Timestamp(end, tz=GB_TZ))
    es = fetch_prices_es(start, end) * eur_to_gbp()
    return [Market("GB", gb, DT_GB, GB_TZ), Market("Spain", es, DT_ES, ES_TZ)]


def compare(market: Market) -> dict[str, float]:
    """
    One year in one market: the LP with perfect foresight, the LP planned on the
    regression forecast (settled at real prices), the naive rule, and the investment
    case for both LPs. Keys ending _forecast are the forecast strategy.
    """
    a = load_assumptions()
    prices = market.prices
    forecast = plans(market.history, market.tz)["regression forecast"]
    lp = schedule_year(prices, "lp", dt=market.dt, tz=market.tz)
    lp_forecast = schedule_year(prices, "lp", dt=market.dt, tz=market.tz, plan_prices=forecast)
    naive = schedule_year(prices, "naive", dt=market.dt, tz=market.tz)
    lp_daily = daily_summary(prices, lp, dt=market.dt)
    forecast_daily = daily_summary(prices, lp_forecast, dt=market.dt)
    naive_daily = daily_summary(prices, naive, dt=market.dt)
    finance = evaluate(a, trading_year(prices, lp, market.dt))
    finance_forecast = evaluate(a, trading_year(prices, lp_forecast, market.dt))
    return {"mean_price": prices.mean(),
            "average_daily_spread": daily_spread(prices, market.tz).mean(),
            "lp_profit": lp_daily["profit"].sum(), "naive_profit": naive_daily["profit"].sum(),
            "uplift_pct": uplift_pct(lp_daily["profit"].sum(), naive_daily["profit"].sum()),
            "cycles": equivalent_cycles(lp_daily["discharged_mwh"].sum()),
            "idle_days": int(lp_daily["idle"].sum()),
            "net_revenue": finance["net_revenue"], "npv": finance["npv"], "irr": finance["irr"],
            "lcos": finance["lcos"], "average_sale_price": finance["average_sale_price"],
            "forecast_mae": mae(forecast, prices),
            "forecast_mae_refitted": mae(rolling_forecast(market.history, YEAR, tz=market.tz), prices),
            "lp_profit_forecast": forecast_daily["profit"].sum(),
            "share_of_perfect_pct": 100.0 * forecast_daily["profit"].sum() / lp_daily["profit"].sum(),
            "net_revenue_forecast": finance_forecast["net_revenue"],
            "npv_forecast": finance_forecast["npv"], "irr_forecast": finance_forecast["irr"],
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
          f"LP with perfect foresight and on the regression forecast (fitted on {TRAIN_YEAR}); "
          f"Spain converted at {eur_to_gbp():.2f} GBP/EUR; "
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
            ("idle days (missing prices)", "idle_days", "{:.0f}"),
            ("forecast MAE (GBP/MWh)", "forecast_mae", "{:.2f}"),
            (f"  refitted monthly on {REFIT_WINDOW_DAYS} days", "forecast_mae_refitted", "{:.2f}"),
            ("LP on forecast: profit after wear", "lp_profit_forecast", "{:,.0f}"),
            ("  share of perfect foresight", "share_of_perfect_pct", "{:.1f} %"),
            ("  net trading revenue (GBP)", "net_revenue_forecast", "{:,.0f}"),
            ("  NPV (GBP)", "npv_forecast", "{:,.0f}"),
            ("  IRR", "irr_forecast", "{:.1%}")]
    print(f"  {'':<32}" + "".join(f"{name:>14}" for name in results))
    for label, key, fmt in rows:
        print(f"  {label:<32}" + "".join(f"{fmt.format(r[key]):>14}" for r in results.values()))
    plot_markets(results, {m.name: hourly_shape(m) for m in ms}, RESULTS / f"markets_{YEAR}.png")


if __name__ == "__main__":
    main()
