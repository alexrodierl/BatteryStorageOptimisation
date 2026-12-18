"""Tests for src/forecast.py: information set, the two forecasts and the error measure."""

import numpy as np
import pandas as pd
import pytest

from forecast import (PriceRegression, between, lagged, local_dates, mae, naive_forecast, rmse,
                      rolling_forecast, year)

CLOCKS_BACK = "2025-10-26"       # a 25-hour GB day
CLOCKS_FORWARD = "2025-03-30"    # a 23-hour GB day
SERIES_START = {"2025-01-20": "2024-12-20", CLOCKS_FORWARD: "2025-03-01", CLOCKS_BACK: "2025-10-01"}


def series(start: str, days: int, seed: int = 0) -> pd.Series:
    """Half-hourly UTC prices with a daily shape and noise."""
    index = pd.date_range(start, periods=days * 48, freq="30min", tz="UTC")
    hours = index.hour + index.minute / 60
    rng = np.random.default_rng(seed)
    return pd.Series(60 + 30 * np.sin(2 * np.pi * hours / 24) + rng.normal(0, 5, len(index)),
                     index=index)


def gb_day(s: pd.Series, date: str) -> pd.Series:
    return s[local_dates(s.index) == np.datetime64(date)]


def test_naive_forecast_is_the_price_a_week_earlier():
    s = series("2025-01-01", 21)
    f = naive_forecast(s)
    t = s.index[20 * 48]
    assert f[t] == s[t - pd.Timedelta(days=7)]
    assert f.iloc[:7 * 48].isna().all()                # nothing a week before the first week


@pytest.mark.parametrize("horizon", [1, 2])
@pytest.mark.parametrize("target", list(SERIES_START))
def test_forecasts_use_no_price_that_is_not_yet_known(horizon, target):
    # Change every price from day (target - horizon + 1) onwards: the forecast for target
    # must not move, because those prices are unknown when it is made.
    s = series(SERIES_START[target], 40)
    s = s[s.index < pd.Timestamp(target, tz="Europe/London") + pd.Timedelta(days=3)]
    unknown_from = np.datetime64(target) - np.timedelta64(horizon - 1, "D")
    changed = s.where(local_dates(s.index) < unknown_from, s + 1000.0)

    model = PriceRegression.fit(s, horizon=horizon)
    for f in (lambda x: model.predict(x), naive_forecast):
        before, after = gb_day(f(s), target), gb_day(f(changed), target)
        assert before.notna().all()
        np.testing.assert_allclose(before.to_numpy(), after.to_numpy())


def test_monthly_refit_sees_neither_the_future_nor_data_outside_its_window():
    # Prices from 2024 to 2025; forecasts for 2025 refitted each month on 365 days.
    s = series("2024-01-01", 731, seed=3)
    base = rolling_forecast(s, 2025)
    assert set(local_dates(base.index).astype("datetime64[Y]").astype(int) + 1970) == {2025}
    assert base.notna().all()

    # Prices from 1 June 2025 are unknown before then: forecasts up to 1 June must not move.
    days = local_dates(s.index)
    future = rolling_forecast(s.where(days < np.datetime64("2025-06-01"), s + 1000.0), 2025)
    known = local_dates(base.index) <= np.datetime64("2025-06-01")
    np.testing.assert_allclose(future[known].to_numpy(), base[known].to_numpy())
    assert not np.allclose(future[~known].to_numpy(), base[~known].to_numpy())

    # The June fit uses June 2024 to May 2025 (and a week of lags): older prices cannot move it.
    old = rolling_forecast(s.where(days >= np.datetime64("2024-05-01"), s + 1000.0), 2025)
    june_on = local_dates(base.index) >= np.datetime64("2025-06-01")
    np.testing.assert_allclose(old[june_on].to_numpy(), base[june_on].to_numpy())
    assert not np.allclose(old[~june_on].to_numpy(), base[~june_on].to_numpy())


def test_a_lag_shorter_than_the_horizon_is_refused():
    with pytest.raises(ValueError, match="not known"):
        lagged(series("2025-01-01", 10), days=1, horizon=2)


def test_regression_recovers_the_coefficients_that_generated_the_prices():
    # November to March (London time = UTC), so day d is rows 48d..48d+47. Generate from
    #   p = 0.3 * yesterday + 0.2 * last week + 0.4 * mean(yesterday) + slot effect + noise
    days, b = 140, (0.3, 0.2, 0.4)
    slot_effect = 10 * np.sin(np.linspace(0, 2 * np.pi, 48))
    rng = np.random.default_rng(3)
    p = np.zeros((days, 48))
    p[:7] = 50 + slot_effect + rng.normal(0, 5, (7, 48))
    for d in range(7, days):
        p[d] = (b[0] * p[d - 1] + b[1] * p[d - 7] + b[2] * p[d - 1].mean() + slot_effect
                + rng.normal(0, 5, 48))
    s = pd.Series(p.ravel(), index=pd.date_range("2024-11-01", periods=days * 48, freq="30min", tz="UTC"))
    model = PriceRegression.fit(s, horizon=1)
    named = dict(zip(model.columns, model.coef))
    assert [named["lag_h"], named["lag_week"], named["mean_day_h"]] == pytest.approx(b, abs=0.05)


def test_regression_beats_naive_on_noisy_daily_shape():
    s = series("2025-01-01", 120, seed=2)
    train, test = s.iloc[:60 * 48], s
    model = PriceRegression.fit(train, horizon=1)
    held_out = s.index >= s.index[60 * 48]
    assert mae(model.predict(test)[held_out], s[held_out]) < mae(naive_forecast(test)[held_out], s[held_out])


def test_mae_ignores_missing_values():
    a = pd.Series([1.0, np.nan, 3.0])
    b = pd.Series([2.0, 5.0, 1.0])
    assert mae(a, b) == pytest.approx(1.5)


def test_year_selects_gb_calendar_days():
    s = series("2024-12-31", 3)
    y = year(s, 2025)
    assert set(local_dates(y.index).astype(str)) == {"2025-01-01", "2025-01-02"}


def test_fit_refuses_data_without_complete_rows():
    with pytest.raises(ValueError, match="no complete rows"):
        PriceRegression.fit(series("2025-01-01", 5), horizon=1)


def test_rmse_squares_errors_before_averaging():
    a = pd.Series([0.0, 0.0, 0.0, np.nan])
    b = pd.Series([3.0, 4.0, 0.0, 9.0])
    assert rmse(a, b) == pytest.approx(np.sqrt(25 / 3))
    assert rmse(a, b) >= mae(a, b)


def test_between_uses_gb_days_and_excludes_the_end():
    s = series("2025-03-29", 4)                      # spans the clocks going forward
    part = between(s, "2025-03-30", "2025-03-31")
    assert len(part) == 46
    assert set(local_dates(part.index).astype(str)) == {"2025-03-30"}


# ---------------------------------------------------------------------------
# Other markets: Spain's quarter-hours in Madrid time
# ---------------------------------------------------------------------------
ES_TZ = "Europe/Madrid"


def quarter_hours(start: str, days: int, seed: int = 0) -> pd.Series:
    index = pd.date_range(start, periods=days * 96, freq="15min", tz="UTC")
    hours = index.hour + index.minute / 60
    rng = np.random.default_rng(seed)
    return pd.Series(50 + 40 * np.cos(2 * np.pi * hours / 24) + rng.normal(0, 3, len(index)), index=index)


def test_quarter_hours_get_96_slot_effects():
    model = PriceRegression.fit(quarter_hours("2025-01-01", 20), horizon=1, tz=ES_TZ)
    assert sum(c.startswith("slot_") for c in model.columns) == 96 and model.tz == ES_TZ


def test_spanish_forecast_never_sees_the_day_it_forecasts():
    # Madrid's clocks go back on 26 October 2025 too; change every price from that Madrid day on.
    s = quarter_hours("2025-10-01", 40)
    unknown_from = np.datetime64("2025-10-26")
    changed = s.where(local_dates(s.index, ES_TZ) < unknown_from, s + 1000.0)
    model = PriceRegression.fit(s, horizon=1, tz=ES_TZ)
    day = local_dates(s.index, ES_TZ) == unknown_from
    for f in (lambda x: model.predict(x), lambda x: naive_forecast(x, ES_TZ)):
        np.testing.assert_allclose(f(s)[day], f(changed)[day])


def test_year_uses_the_market_time_zone():
    # 23:30 UTC on 31 December 2024 is already 2025 in Madrid, not in London.
    s = quarter_hours("2024-12-31", 2)
    first = year(s, 2025, ES_TZ).index[0]
    assert first == pd.Timestamp("2024-12-31 23:00", tz="UTC")
    assert year(s, 2025).index[0] == pd.Timestamp("2025-01-01 00:00", tz="UTC")
