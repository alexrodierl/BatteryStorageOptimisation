"""
Stage 5: what not knowing tomorrow's prices costs, and how uncertain a year's profit is.

Run:  python src/uncertainty.py     (forecasts fitted on 2024, battery traded through 2025)

1. Value of perfect information. The LP plans each day on a forecast, the schedule
   is carried out, and it is paid the real prices. Perfect foresight minus that
   profit is what knowing the prices in advance is worth. This models committing a
   physical schedule before the auction clears; with a price-taking bid that waits
   for the clearing prices the perfect-foresight result applies instead.

2. Monte Carlo. A simulated price year is the regression forecast plus forecast
   errors resampled from 2025 in whole weeks (a block bootstrap, which keeps the
   shape of errors within a day and their persistence across days). The schedule
   was fixed from the forecast before prices were known, so it is the same in every
   simulated year; only the prices it is paid change. Each simulated year's profit
   is schedule_profit() at its prices.

Writes results/uncertainty_<year>_histogram.png.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from backtest import daily_summary, schedule_year, uplift_pct
from battery import DEFAULT_BATTERY, Battery
from battery_lp import DEGRADATION_COST, DT_GB, RESULTS, schedule_profit
from data import GB_TZ, fetch_prices
from forecast import (REFIT_WINDOW_DAYS, TEST_YEAR, TRAIN_YEAR, PriceRegression, mae, naive_forecast,
                      rolling_forecast, year)

N_YEARS = 1000          # simulated price years
BLOCK_DAYS = 7          # length of each resampled block of errors, days
PERIODS_PER_DAY = 48    # half-hours per UTC day: blocks start at UTC midnight
PERCENTILES = (5, 95)
SEED = 2025             # fixed so the reported distribution reproduces
PERFECT = "perfect foresight"
REFITTED = "regression, refitted"   # forecast.rolling_forecast: reported for comparison only


# ---------------------------------------------------------------------------
# 1. Forecast-then-optimise against perfect foresight
# ---------------------------------------------------------------------------
def plans(history: pd.Series, tz: str = GB_TZ, efa: bool = False,
          test_year: int = TEST_YEAR) -> dict[str, pd.Series]:
    """
    The forecasts the LP plans each test_year day on, fitted on the year before, with
    days in time zone `tz` (EFA days with efa=True, for stacking). The regression falls
    back to the naive forecast where one of its lags is missing. Every value is known a
    day ahead: the regression coefficients were fitted before test_year.
    """
    naive = naive_forecast(history, tz)
    regression = PriceRegression.fit(year(history, test_year - 1, tz), horizon=1, tz=tz).predict(history)
    return {"regression forecast": year(regression.fillna(naive), test_year, tz, efa),
            "naive forecast": year(naive, test_year, tz, efa)}


def value_of_information(prices: pd.Series, forecasts: dict[str, pd.Series],
                         battery: Battery = DEFAULT_BATTERY,
                         ) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """
    Annual profit of the LP planned on the real prices (perfect foresight, the first
    row) and on each forecast, always settled at the real prices.
    Returns a table (MAE, profit, idle days, gap to perfect foresight, share of it,
    uplift over the naive rule) and the schedules, keyed like the table's rows.
    """
    plan_series = {PERFECT: None} | forecasts
    schedules, rows = {}, {}
    for name, plan in plan_series.items():
        schedule = schedule_year(prices, "lp", plan_prices=plan, battery=battery)
        daily = daily_summary(prices, schedule)
        schedules[name] = schedule
        rows[name] = {"mae": 0.0 if plan is None else mae(plan, prices),
                      "profit": daily["profit"].sum(), "idle_days": int(daily["idle"].sum())}
    naive_rule = daily_summary(prices, schedule_year(prices, "naive", battery=battery))["profit"].sum()
    table = pd.DataFrame(rows).T
    perfect = table.loc[PERFECT, "profit"]
    table["gap"] = perfect - table["profit"]
    table["share_of_perfect_pct"] = 100.0 * table["profit"] / perfect
    table["uplift_over_naive_rule_pct"] = uplift_pct(table["profit"], naive_rule)
    return table, schedules


# ---------------------------------------------------------------------------
# 2. Monte Carlo over price years
# ---------------------------------------------------------------------------
def block_bootstrap(errors: np.ndarray, n_years: int, block_days: int,
                    rng: np.random.Generator) -> np.ndarray:
    """
    n_years resampled error series, each as long as `errors`, built from blocks of
    block_days whole UTC days copied from `errors`. Blocks start at UTC midnight so
    each error keeps its time of day. Blocks containing a missing error are never drawn.
    Returns an array of shape (n_years, len(errors)).
    """
    block = block_days * PERIODS_PER_DAY
    starts = np.arange(0, len(errors) - block + 1, PERIODS_PER_DAY)
    starts = starts[[not np.isnan(errors[s:s + block]).any() for s in starts]]
    if len(starts) == 0:
        raise ValueError("no complete block of errors to resample")
    n_blocks = -(-len(errors) // block)                      # ceiling division
    chosen = rng.choice(starts, size=(n_years, n_blocks))
    offsets = np.arange(block)
    paths = errors[(chosen[:, :, None] + offsets).reshape(n_years, -1)]
    return paths[:, :len(errors)]


def simulate_profits(plan: pd.Series, schedule: pd.DataFrame, errors: pd.Series,
                     n_years: int = N_YEARS, block_days: int = BLOCK_DAYS,
                     seed: int = SEED, deg_cost: float = DEGRADATION_COST,
                     dt: float = DT_GB) -> np.ndarray:
    """
    Annual profit of a fixed schedule in n_years simulated price years:
        simulated price = plan + resampled error,   profit = schedule_profit(simulated, c, d).
    Periods where the battery is idle have c = d = 0, so their price does not matter.
    """
    c = schedule["charge_mw"].to_numpy()
    d = schedule["discharge_mw"].to_numpy()
    base = plan.reindex(schedule.index).fillna(0.0).to_numpy()
    paths = block_bootstrap(errors.reindex(schedule.index).to_numpy(), n_years, block_days,
                            np.random.default_rng(seed))
    paths = np.nan_to_num(paths)
    return np.array([schedule_profit(base + e, c, d, dt, deg_cost) for e in paths])


def plot_histogram(profits: np.ndarray, actual: float, perfect: float, title: str,
                   path: Path) -> None:
    """Histogram of simulated annual profit, with the actual and perfect-foresight values."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lo, hi = np.percentile(profits, PERCENTILES)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.hist(profits / 1e6, bins=40, color="tab:blue", alpha=0.7)
    ax.axvline(profits.mean() / 1e6, color="black", label=f"mean {profits.mean() / 1e6:.3f}m")
    for v in (lo, hi):
        ax.axvline(v / 1e6, color="black", ls="--", lw=1)
    ax.axvline(actual / 1e6, color="tab:red", label=f"actual {TEST_YEAR} {actual / 1e6:.3f}m")
    ax.axvline(perfect / 1e6, color="tab:green", label=f"perfect foresight {perfect / 1e6:.3f}m")
    ax.set_xlabel("annual profit after degradation (GBP million)")
    ax.set_ylabel("simulated years")
    ax.set_title(title + f"; dashed: {PERCENTILES[0]}th and {PERCENTILES[1]}th percentiles",
                 fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


# ---------------------------------------------------------------------------
def main() -> None:
    """Value of perfect information and the Monte Carlo; print and save."""
    history = fetch_prices(f"{TRAIN_YEAR}-01-01", f"{TEST_YEAR + 1}-01-01")
    prices = year(history, TEST_YEAR)
    forecasts = plans(history)
    refitted = rolling_forecast(history, TEST_YEAR).fillna(forecasts["naive forecast"])

    table, schedules = value_of_information(prices, forecasts | {REFITTED: refitted})
    print(f"\nGB {TEST_YEAR}: LP planned on each price series, paid the real prices "
          f"(forecasts fitted on {TRAIN_YEAR}; '{REFITTED}' refitted monthly on the last "
          f"{REFIT_WINDOW_DAYS} days)")
    print(f"  {'plan':<22} {'MAE':>6} {'profit':>12} {'% of perfect':>13} "
          f"{'gap (VoPI)':>11} {'vs naive rule':>14} {'idle days':>10}")
    for name, r in table.iterrows():
        print(f"  {name:<22} {r['mae']:>6.2f} {r['profit']:>12,.0f} "
              f"{r['share_of_perfect_pct']:>12.1f}% {r['gap']:>11,.0f} "
              f"{r['uplift_over_naive_rule_pct']:>13.1f}% {r['idle_days']:>10.0f}")

    plan = forecasts["regression forecast"]
    profits = simulate_profits(plan, schedules["regression forecast"], prices - plan)
    lo, hi = np.percentile(profits, PERCENTILES)
    actual = table.loc["regression forecast", "profit"]
    print(f"\nMonte Carlo: {N_YEARS} price years = regression forecast + {BLOCK_DAYS}-day blocks "
          f"of {TEST_YEAR} forecast errors")
    print(f"  mean {profits.mean():,.0f}   std {profits.std():,.0f}   "
          f"P{PERCENTILES[0]} {lo:,.0f}   P{PERCENTILES[1]} {hi:,.0f}")
    print(f"  actual {TEST_YEAR} outcome {actual:,.0f} is at percentile "
          f"{100.0 * np.mean(profits < actual):.0f}")
    plot_histogram(profits, actual, table.loc[PERFECT, "profit"],
                   f"GB {TEST_YEAR}: LP on regression forecast, {N_YEARS} simulated price years",
                   RESULTS / f"uncertainty_{TEST_YEAR}_histogram.png")


if __name__ == "__main__":
    main()
