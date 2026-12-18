"""
Forecast GB half-hourly prices using only what is known when the forecast is made.

Run:  python src/forecast.py     (MAE and RMSE: fit Jan-Sep 2025 and test Oct-Dec 2025;
                                  fit 2024 and test all of 2025; save a chart)

Information set
---------------
A schedule for GB day D is committed on the morning of D-1, so every price up to
the end of D-1 is known and nothing from D is. A forecast `horizon` days ahead
(horizon 1 for D itself, 2 for D+1) may use prices up to the end of day D - horizon.

Two forecasts:
* naive: the price at the same time one week earlier (captures weekly and daily shape).
* regression: ordinary least squares on
      p_t = b1 * p(t - h days) + b2 * p(t - 7 days) + b3 * mean(day D - h)
            + a_slot(t) + g_weekday(t) + e_t
  where a_slot is one of 48 half-hour-of-day effects (local clock time) and
  g_weekday one of six day-of-week effects (Monday is the reference). The 48 slot
  effects act as the intercept, so no separate constant is fitted.

Lags are taken in elapsed time (UTC): "7 days earlier" is 168 hours earlier. In the
week after a clock change that is one hour off the local clock time, which is a
small error on two weeks a year and keeps the lags free of missing or repeated times.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from battery_lp import RESULTS
from data import GB_TZ, fetch_prices

TRAIN_YEAR = 2024          # fit for the operational forecasts used through all of TEST_YEAR
TEST_YEAR = 2025
SPLIT_DATE = "2025-10-01"  # within-year check: fit Jan to Sep, test Oct to Dec
WEEK = 7                  # days: lag of the naive forecast
SLOTS_PER_DAY = 48        # half-hours in a normal day; local slot = 2 * hour + minute // 30
WEEKDAYS = 7


# ---------------------------------------------------------------------------
# 1. Lagged prices that respect the information set
# ---------------------------------------------------------------------------
def local_dates(index: pd.DatetimeIndex) -> np.ndarray:
    """GB calendar day (London time) of each UTC timestamp, as numpy datetime64[D]."""
    return index.tz_convert(GB_TZ).tz_localize(None).to_numpy().astype("datetime64[D]")


def lagged(prices: pd.Series, days: int, horizon: int) -> pd.Series:
    """
    Price `days` x 24 hours before each timestamp, known `horizon` days ahead.

    On a 25-hour day (clocks go back) the last hour minus 24 hours lands in the same
    GB day, which would leak prices that are not yet known. Such values are replaced
    by the price one further day back, which is always early enough.
    """
    if days < horizon:
        raise ValueError(f"a {days}-day lag is not known {horizon} days ahead")
    target_day = local_dates(prices.index)

    def shifted(d: int) -> tuple[pd.Series, np.ndarray]:
        value = prices.shift(freq=pd.Timedelta(days=d)).reindex(prices.index)
        source_day = local_dates(prices.index - pd.Timedelta(days=d))
        known = (target_day - source_day).astype(int) >= horizon
        return value, known

    value, known = shifted(days)
    fallback, _ = shifted(days + 1)
    return value.where(known, fallback)


def naive_forecast(prices: pd.Series) -> pd.Series:
    """Same time last week: p_hat_t = p(t - 7 days). Known up to seven days ahead."""
    return lagged(prices, WEEK, horizon=1).rename("naive")


# ---------------------------------------------------------------------------
# 2. Regression on lagged prices, time of day and day of week
# ---------------------------------------------------------------------------
def features(prices: pd.Series, horizon: int) -> pd.DataFrame:
    """Design matrix for the regression (one row per half-hour; NaN where a lag is missing)."""
    local = prices.index.tz_convert(GB_TZ)
    dates = local_dates(prices.index)
    daily_mean = prices.groupby(dates).mean()

    x = pd.DataFrame(index=prices.index)
    x["lag_h"] = lagged(prices, horizon, horizon)
    x["lag_week"] = lagged(prices, WEEK, horizon)
    x["mean_day_h"] = daily_mean.reindex(dates - np.timedelta64(horizon, "D")).to_numpy()

    slot = pd.Categorical(2 * local.hour + local.minute // 30, categories=range(SLOTS_PER_DAY))
    weekday = pd.Categorical(local.dayofweek, categories=range(WEEKDAYS))
    dummies = pd.concat([pd.get_dummies(slot, prefix="slot", dtype=float),
                         pd.get_dummies(weekday, prefix="dow", dtype=float, drop_first=True)],
                        axis=1)
    dummies.index = prices.index
    return pd.concat([x, dummies], axis=1)


@dataclass(frozen=True)
class PriceRegression:
    """Least-squares coefficients for one forecast horizon."""
    horizon: int
    columns: tuple[str, ...]
    coef: np.ndarray

    @classmethod
    def fit(cls, prices: pd.Series, horizon: int = 1) -> "PriceRegression":
        """Minimise sum_t (p_t - x_t . beta)^2 over the rows with every feature and the price known."""
        x = features(prices, horizon)
        rows = x.notna().all(axis=1) & prices.notna()
        if not rows.any():
            raise ValueError("no complete rows to fit the regression on")
        coef, *_ = np.linalg.lstsq(x[rows].to_numpy(), prices[rows].to_numpy(), rcond=None)
        return cls(horizon, tuple(x.columns), coef)

    def predict(self, prices: pd.Series) -> pd.Series:
        """Forecast every timestamp in `prices` from its own lags (NaN where a lag is missing)."""
        x = features(prices, self.horizon)[list(self.columns)]
        return pd.Series(x.to_numpy() @ self.coef, index=prices.index, name="regression")


def mae(forecast: pd.Series, actual: pd.Series) -> float:
    """Mean absolute error over the timestamps where both are known."""
    both = forecast.notna() & actual.notna()
    return float((forecast[both] - actual[both]).abs().mean())


def rmse(forecast: pd.Series, actual: pd.Series) -> float:
    """Root mean squared error over the timestamps where both are known. Punishes large
    misses (price spikes) more than MAE does, so RMSE >= MAE always."""
    both = forecast.notna() & actual.notna()
    return float(np.sqrt(((forecast[both] - actual[both]) ** 2).mean()))


def between(series: pd.Series, start: str, end: str) -> pd.Series:
    """The part of a UTC-indexed series on GB calendar days in [start, end)."""
    days = local_dates(series.index)
    return series[(days >= np.datetime64(start)) & (days < np.datetime64(end))]


def year(series: pd.Series, y: int) -> pd.Series:
    """The part of a UTC-indexed series that falls in GB calendar year y."""
    return between(series, f"{y}-01-01", f"{y + 1}-01-01")


# ---------------------------------------------------------------------------
# 3. Report
# ---------------------------------------------------------------------------
def plot_week(actual: pd.Series, forecasts: dict[str, pd.Series], title: str, path: Path) -> None:
    """One week of actual prices against both forecasts."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 4))
    local = actual.index.tz_convert(GB_TZ)
    ax.plot(local, actual, color="black", lw=1.5, label="actual")
    for name, f in forecasts.items():
        ax.plot(local, f.reindex(actual.index), lw=1, label=name)
    ax.set_ylabel("price (GBP/MWh)")
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False, ncol=3)
    fig.autofmt_xdate()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


def error_table(forecasts: dict[str, pd.Series], actual: pd.Series) -> pd.DataFrame:
    """MAE and RMSE (GBP/MWh) of each forecast against the actual prices."""
    return pd.DataFrame({name: {"mae": mae(f, actual), "rmse": rmse(f, actual)}
                         for name, f in forecasts.items()}).T


def print_errors(title: str, table: pd.DataFrame) -> None:
    """Print an error table with a heading."""
    print(f"\n{title}")
    print(f"  {'forecast':<30} {'MAE':>7} {'RMSE':>7}   (GBP/MWh)")
    for name, r in table.iterrows():
        print(f"  {name:<30} {r['mae']:>7.2f} {r['rmse']:>7.2f}")


def main() -> None:
    """Fit both forecasts, print MAE and RMSE for both test splits, save the chart."""
    prices = fetch_prices(f"{TRAIN_YEAR}-01-01", f"{TEST_YEAR + 1}-01-01")
    naive = naive_forecast(prices)

    # 1. Within-year split: fit on January to September, test on October to December.
    start = f"{TEST_YEAR}-01-01"
    end = f"{TEST_YEAR + 1}-01-01"
    split_model = PriceRegression.fit(between(prices, start, SPLIT_DATE), horizon=1)
    held_out = between(prices, SPLIT_DATE, end)
    print_errors(f"Fitted on GB {start} to {SPLIT_DATE}, tested on {SPLIT_DATE} to {end}",
                 error_table({"naive (same time last week)": between(naive, SPLIT_DATE, end),
                              "regression, day ahead": between(split_model.predict(prices),
                                                               SPLIT_DATE, end)}, held_out))

    # 2. Operational forecasts for the whole of TEST_YEAR, fitted on the year before.
    model = PriceRegression.fit(year(prices, TRAIN_YEAR), horizon=1)
    two_day = PriceRegression.fit(year(prices, TRAIN_YEAR), horizon=2)
    actual = year(prices, TEST_YEAR)
    forecasts = {"naive (same time last week)": year(naive, TEST_YEAR),
                 "regression, day ahead": year(model.predict(prices), TEST_YEAR),
                 "regression, two days ahead": year(two_day.predict(prices), TEST_YEAR)}
    print_errors(f"Fitted on GB {TRAIN_YEAR}, tested on all of GB {TEST_YEAR}",
                 error_table(forecasts, actual))
    named = dict(zip(model.columns, model.coef))
    print(f"  day-ahead coefficients: yesterday {named['lag_h']:.3f}, last week "
          f"{named['lag_week']:.3f}, yesterday's mean {named['mean_day_h']:.3f}")

    week = actual["2025-03-10":"2025-03-17"]
    plot_week(week, dict(list(forecasts.items())[:2]),
              f"GB, week of 10 March {TEST_YEAR}: forecasts against actual prices",
              RESULTS / f"forecast_{TEST_YEAR}_week.png")


if __name__ == "__main__":
    main()
