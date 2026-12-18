"""
Forecast day-ahead prices using only what is known when the forecast is made.

Built for GB half-hours; every function also takes a time zone, and the slot of day
follows the period length of the data, so Spain's quarter-hours (Europe/Madrid) use
the same model.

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
  where a_slot is one of the slot-of-day effects (48 for half-hours, 96 for
  quarter-hours; local clock time) and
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
from data import EFA_DAY_OFFSET, GB_TZ, fetch_prices

TRAIN_YEAR = 2024          # fit for the operational forecasts used through all of TEST_YEAR
TEST_YEAR = 2025
SPLIT_DATE = "2025-10-01"  # within-year check: fit Jan to Sep, test Oct to Dec
WEEK = 7                  # days: lag of the naive forecast
MINUTES_PER_DAY = 24 * 60
WEEKDAYS = 7
REFIT_WINDOW_DAYS = 365   # rolling refit (rolling_forecast): days of history in each monthly fit


# ---------------------------------------------------------------------------
# 1. Lagged prices that respect the information set
# ---------------------------------------------------------------------------
def local_dates(index: pd.DatetimeIndex, tz: str = GB_TZ, efa: bool = False) -> np.ndarray:
    """
    Local calendar day (London time by default) of each UTC timestamp, as datetime64[D];
    with efa=True the EFA day (23:00 to 23:00 local, named after the day it ends on).
    """
    local = index.tz_convert(tz).tz_localize(None)
    return (local + EFA_DAY_OFFSET if efa else local).to_numpy().astype("datetime64[D]")


def period_minutes(index: pd.DatetimeIndex) -> int:
    """Length of one period of a regular UTC grid, in minutes (30 for GB, 15 for Spain)."""
    if len(index) < 2:
        raise ValueError("need at least two timestamps to find the period length")
    return int((index[1] - index[0]) / pd.Timedelta(minutes=1))


def lagged(prices: pd.Series, days: int, horizon: int, tz: str = GB_TZ) -> pd.Series:
    """
    Price `days` x 24 hours before each timestamp, known `horizon` days ahead
    (days are local calendar days in `tz`).

    On a 25-hour day (clocks go back) the last hour minus 24 hours lands in the same
    GB day, which would leak prices that are not yet known. Such values are replaced
    by the price one further day back, which is always early enough.
    """
    if days < horizon:
        raise ValueError(f"a {days}-day lag is not known {horizon} days ahead")
    target_day = local_dates(prices.index, tz)

    def shifted(d: int) -> tuple[pd.Series, np.ndarray]:
        value = prices.shift(freq=pd.Timedelta(days=d)).reindex(prices.index)
        source_day = local_dates(prices.index - pd.Timedelta(days=d), tz)
        known = (target_day - source_day).astype(int) >= horizon
        return value, known

    value, known = shifted(days)
    fallback, _ = shifted(days + 1)
    return value.where(known, fallback)


def naive_forecast(prices: pd.Series, tz: str = GB_TZ) -> pd.Series:
    """Same time last week: p_hat_t = p(t - 7 days). Known up to seven days ahead."""
    return lagged(prices, WEEK, horizon=1, tz=tz).rename("naive")


# ---------------------------------------------------------------------------
# 2. Regression on lagged prices, time of day and day of week
# ---------------------------------------------------------------------------
def features(prices: pd.Series, horizon: int, tz: str = GB_TZ) -> pd.DataFrame:
    """Design matrix for the regression (one row per period; NaN where a lag is missing)."""
    local = prices.index.tz_convert(tz)
    dates = local_dates(prices.index, tz)
    daily_mean = prices.groupby(dates).mean()

    x = pd.DataFrame(index=prices.index)
    x["lag_h"] = lagged(prices, horizon, horizon, tz)
    x["lag_week"] = lagged(prices, WEEK, horizon, tz)
    x["mean_day_h"] = daily_mean.reindex(dates - np.timedelta64(horizon, "D")).to_numpy()

    minutes = period_minutes(prices.index)
    slot = pd.Categorical((60 * local.hour + local.minute) // minutes,
                          categories=range(MINUTES_PER_DAY // minutes))
    weekday = pd.Categorical(local.dayofweek, categories=range(WEEKDAYS))
    dummies = pd.concat([pd.get_dummies(slot, prefix="slot", dtype=float),
                         pd.get_dummies(weekday, prefix="dow", dtype=float, drop_first=True)],
                        axis=1)
    dummies.index = prices.index
    return pd.concat([x, dummies], axis=1)


@dataclass(frozen=True)
class PriceRegression:
    """Least-squares coefficients for one forecast horizon in one market's time zone."""
    horizon: int
    columns: tuple[str, ...]
    coef: np.ndarray
    tz: str = GB_TZ

    @classmethod
    def fit(cls, prices: pd.Series, horizon: int = 1, tz: str = GB_TZ) -> "PriceRegression":
        """Minimise sum_t (p_t - x_t . beta)^2 over the rows with every feature and the price known."""
        x = features(prices, horizon, tz)
        rows = x.notna().all(axis=1) & prices.notna()
        if not rows.any():
            raise ValueError("no complete rows to fit the regression on")
        coef, *_ = np.linalg.lstsq(x[rows].to_numpy(), prices[rows].to_numpy(), rcond=None)
        return cls(horizon, tuple(x.columns), coef, tz)

    def predict(self, prices: pd.Series) -> pd.Series:
        """Forecast every timestamp in `prices` from its own lags (NaN where a lag is missing)."""
        x = features(prices, self.horizon, self.tz)[list(self.columns)]
        return pd.Series(x.to_numpy() @ self.coef, index=prices.index, name="regression")


def rolling_forecast(prices: pd.Series, y: int, horizon: int = 1, window_days: int = REFIT_WINDOW_DAYS,
                     tz: str = GB_TZ) -> pd.Series:
    """
    The regression refitted at the start of each local month of year y on the
    window_days days before it, and used for that month only.

    A forecast for day D made `horizon` days ahead may use prices up to the end of day
    D - horizon, so the fit for month M ends on day M - horizon (inclusive): its last
    day is known for every day of M. Returns forecasts for the local days of year y.
    """
    parts = []
    for month in pd.date_range(f"{y}-01-01", f"{y + 1}-01-01", freq="MS", inclusive="left"):
        fit_end = month - pd.Timedelta(days=horizon - 1)          # exclusive
        fit_start = fit_end - pd.Timedelta(days=window_days)
        model = PriceRegression.fit(between(prices, f"{fit_start:%Y-%m-%d}", f"{fit_end:%Y-%m-%d}", tz),
                                    horizon, tz)
        next_month = month + pd.offsets.MonthBegin(1)
        parts.append(between(model.predict(prices), f"{month:%Y-%m-%d}", f"{next_month:%Y-%m-%d}", tz))
    return pd.concat(parts).rename("rolling regression")


def mae(forecast: pd.Series, actual: pd.Series) -> float:
    """Mean absolute error over the timestamps where both are known."""
    both = forecast.notna() & actual.notna()
    return float((forecast[both] - actual[both]).abs().mean())


def rmse(forecast: pd.Series, actual: pd.Series) -> float:
    """Root mean squared error over the timestamps where both are known. Punishes large
    misses (price spikes) more than MAE does, so RMSE >= MAE always."""
    both = forecast.notna() & actual.notna()
    return float(np.sqrt(((forecast[both] - actual[both]) ** 2).mean()))


def between(series: pd.Series, start: str, end: str, tz: str = GB_TZ, efa: bool = False) -> pd.Series:
    """The part of a UTC-indexed series on local calendar days (or EFA days) in [start, end)."""
    days = local_dates(series.index, tz, efa)
    return series[(days >= np.datetime64(start)) & (days < np.datetime64(end))]


def year(series: pd.Series, y: int, tz: str = GB_TZ, efa: bool = False) -> pd.Series:
    """The part of a UTC-indexed series that falls in local calendar year y (or its EFA days)."""
    return between(series, f"{y}-01-01", f"{y + 1}-01-01", tz, efa)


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

    # 3. Refitted each month on the previous REFIT_WINDOW_DAYS days, against the fixed fit.
    fixed = forecasts["regression, day ahead"]
    rolling = rolling_forecast(prices, TEST_YEAR)
    print(f"\nDay-ahead regression on GB {TEST_YEAR}: fitted once on {TRAIN_YEAR}, or refitted monthly "
          f"on the last {REFIT_WINDOW_DAYS} days")
    for name, f in (("fitted once", fixed), ("refitted monthly", rolling)):
        print(f"  {name:<18} MAE {mae(f, actual):6.2f}   RMSE {rmse(f, actual):6.2f}   "
              f"mean error (actual - forecast) {(actual - f.reindex(actual.index)).mean():+6.2f}")

    week = actual["2025-03-10":"2025-03-17"]
    plot_week(week, dict(list(forecasts.items())[:2]),
              f"GB, week of 10 March {TEST_YEAR}: forecasts against actual prices",
              RESULTS / f"forecast_{TEST_YEAR}_week.png")


if __name__ == "__main__":
    main()
