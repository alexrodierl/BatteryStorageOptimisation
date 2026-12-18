"""Tests for the cleaning steps in src/data.py. No network needed."""

import numpy as np
import pandas as pd
import pytest

from data import (MAX_GAP_FILL, by_day, clean_dc_blocks, clean_prices, day_keys, fetch_dc_prices, fetch_prices,
                  omie_day_series, parse_omie_day, prices_for_day, reserve_on_grid, save_cache)


def raw_rows(prices, start="2025-01-01T00:00Z", provider="APXMIDP", volume=100.0):
    """Build raw MID-style rows: one per half-hour, starting at `start`."""
    times = pd.date_range(start, periods=len(prices), freq="30min")
    return pd.DataFrame({
        "startTime": times.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataProvider": provider,
        "price": prices,
        "volume": volume,
    })


def test_complete_day_passes_through_unchanged():
    raw = raw_rows(np.arange(48, dtype=float))
    s = clean_prices(raw, "2025-01-01", "2025-01-02")
    assert len(s) == 48
    assert s.index.tz is not None and str(s.index.tz) == "UTC"
    np.testing.assert_array_equal(s.to_numpy(), np.arange(48))


def test_duplicates_are_removed_keeping_last():
    raw = raw_rows([10.0, 20.0, 30.0, 40.0])
    dup = raw.iloc[[1]].assign(price=99.0)          # same half-hour, revised price
    s = clean_prices(pd.concat([raw, dup]), "2025-01-01T00:00", "2025-01-01T02:00")
    assert len(s) == 4
    assert s.iloc[1] == 99.0


def test_other_provider_and_zero_volume_rows_are_dropped():
    good = raw_rows([50.0, 60.0, 70.0])
    n2ex = raw_rows([0.0, 0.0, 0.0], provider="N2EXMIDP", volume=0.0)
    s = clean_prices(pd.concat([good, n2ex]), "2025-01-01T00:00", "2025-01-01T01:30")
    np.testing.assert_array_equal(s.to_numpy(), [50.0, 60.0, 70.0])

    zero_vol = raw_rows([50.0, 0.0, 70.0])
    zero_vol.loc[1, "volume"] = 0.0                 # no trades: price 0 is not real
    s = clean_prices(zero_vol, "2025-01-01T00:00", "2025-01-01T01:30")
    assert s.iloc[1] == pytest.approx(60.0)         # treated as a gap, then filled


def test_short_gap_is_interpolated():
    raw = raw_rows([10.0, 20.0, 30.0, 40.0, 50.0]).drop(index=[1, 2])
    s = clean_prices(raw, "2025-01-01T00:00", "2025-01-01T02:30")
    np.testing.assert_allclose(s.to_numpy(), [10, 20, 30, 40, 50])


def test_long_gap_is_left_missing():
    n = MAX_GAP_FILL + 1
    prices = np.arange(n + 2, dtype=float)
    raw = raw_rows(prices).drop(index=range(1, n + 1))
    s = clean_prices(raw, "2025-01-01T00:00", pd.Timestamp("2025-01-01") + (n + 2) * pd.Timedelta("30min"))
    assert s.iloc[1:n + 1].isna().all()
    assert s.iloc[0] == 0 and s.iloc[-1] == n + 1


def test_missing_edges_are_not_extrapolated():
    raw = raw_rows([10.0, 20.0, 30.0], start="2025-01-01T00:30Z")
    s = clean_prices(raw, "2025-01-01T00:00", "2025-01-01T02:30")   # slots 00:00..02:00
    assert len(s) == 5
    assert np.isnan(s.iloc[0]) and np.isnan(s.iloc[-1])


def test_clock_change_days_have_46_and_50_periods():
    # London clocks go forward on 2025-03-30 and back on 2025-10-26.
    for date, expected in [("2025-03-30", 46), ("2025-10-26", 50), ("2025-06-21", 48)]:
        start = pd.Timestamp(date).tz_localize("Europe/London").tz_convert("UTC") - pd.Timedelta("1D")
        raw = raw_rows(np.ones(48 * 3), start=start)
        s = clean_prices(raw, start, start + pd.Timedelta("3D"))
        assert len(prices_for_day(s, date)) == expected


def test_prices_for_day_rejects_unfilled_gaps():
    raw = raw_rows(np.ones(48)).drop(index=range(10, 20))
    s = clean_prices(raw, "2025-01-01", "2025-01-02")
    with pytest.raises(ValueError, match="missing"):
        prices_for_day(s, "2025-01-01")


def test_fetch_uses_cache_without_downloading(tmp_path, monkeypatch):
    path = tmp_path / "prices.csv"
    s = clean_prices(raw_rows(np.arange(48, dtype=float)), "2025-01-01", "2025-01-02")
    save_cache(s, path)

    def no_network(*args, **kwargs):
        raise AssertionError("should have used the cache")
    monkeypatch.setattr("data.download_raw", no_network)

    out = fetch_prices("2025-01-01", "2025-01-02", cache_path=path)
    pd.testing.assert_series_equal(out, s, check_freq=False, check_names=False)


# --- Spain (OMIE) ----------------------------------------------------------

def omie_text(date: str, prices) -> str:
    y, mth, d = date.split("-")
    rows = [f"{y};{mth};{d};{i + 1};{p};{p};" for i, p in enumerate(prices)]
    return "MARGINALPDBC;\n" + "\n".join(rows) + "\n*\n"


def test_parse_omie_reads_spanish_column():
    text = "MARGINALPDBC;\n2025;01;15;1;10.0;132.4;\n2025;01;15;2;11.0;122.4;\n*\n"
    date, prices = parse_omie_day(text)
    assert date == pd.Timestamp("2025-01-15")
    np.testing.assert_array_equal(prices, [132.4, 122.4])


def test_parse_omie_refuses_empty_or_shuffled_files():
    with pytest.raises(ValueError, match="no price rows"):
        parse_omie_day("MARGINALPDBC;\n*\n")
    with pytest.raises(ValueError, match="out of order"):
        parse_omie_day("2025;01;15;2;1;1;\n2025;01;15;1;1;1;\n")


@pytest.mark.parametrize("date, periods, quarters", [
    ("2025-01-15", 24, 96),        # hourly, normal day: each hour repeated four times
    ("2025-03-30", 23, 92),        # hourly, clocks forward
    ("2025-10-15", 96, 96),        # quarter-hourly
    ("2025-10-26", 100, 100),      # quarter-hourly, clocks back
])
def test_omie_day_series_fills_the_local_day(date, periods, quarters):
    s = omie_day_series(*parse_omie_day(omie_text(date, np.arange(periods, dtype=float))))
    assert len(s) == quarters
    assert s.index[0] == pd.Timestamp(date, tz="Europe/Madrid").tz_convert("UTC")
    if periods < quarters:
        np.testing.assert_array_equal(s.iloc[:8], [0, 0, 0, 0, 1, 1, 1, 1])


def test_omie_day_with_the_wrong_number_of_periods_is_refused():
    with pytest.raises(ValueError, match="periods for a"):
        omie_day_series(pd.Timestamp("2025-01-15"), np.zeros(30))


def test_by_day_uses_the_requested_time_zone():
    index = pd.date_range("2025-01-14T23:00Z", periods=96, freq="15min")
    s = pd.Series(1.0, index=index)
    assert by_day(s, "Europe/Madrid").ngroups == 1
    assert by_day(s).ngroups == 2                 # 23:00 UTC is still the 14th in London


# ---------------------------------------------------------------------------
# Dynamic Containment (NESO EAC results)
# ---------------------------------------------------------------------------
def dc_records(starts, low, high):
    return pd.DataFrame([{"auctionProduct": product, "deliveryStart": s, "clearingPrice": str(p)}
                         for s, lo, hi in zip(starts, low, high)
                         for product, p in (("DCL", lo), ("DCH", hi))])


def test_dc_blocks_are_one_row_per_block_with_low_and_high():
    blocks = clean_dc_blocks(dc_records(["2025-01-01T03:00:00", "2024-12-31T23:00:00"], [4.0, 2.5], [1.0, 3.0]))
    assert list(blocks.columns) == ["low", "high"] and blocks.index.tz is not None
    assert blocks.index[0] == pd.Timestamp("2024-12-31 23:00", tz="UTC")       # sorted
    assert blocks.loc[pd.Timestamp("2025-01-01 03:00", tz="UTC"), "low"] == 4.0


def test_duplicate_dc_prices_are_refused():
    with pytest.raises(ValueError):
        clean_dc_blocks(dc_records(["2025-01-01T03:00:00"] * 2, [4.0, 5.0], [1.0, 1.0]))


def test_reserve_on_grid_follows_block_lengths_including_clock_change():
    # A 5-hour block on the night the clocks go back: it runs until the next block starts.
    blocks = clean_dc_blocks(dc_records(["2025-10-25T22:00:00", "2025-10-26T03:00:00"], [1.0, 5.0], [7.0, 5.0]))
    grid = pd.date_range("2025-10-25 21:30", "2025-10-26 07:30", freq="30min", tz="UTC")
    r = reserve_on_grid(blocks, grid)
    assert np.isnan(r["low"].iloc[0]) and r["block"].iloc[0] == -1             # before the first block
    five_hours = r.loc["2025-10-25 22:00":"2025-10-26 02:30"]
    assert len(five_hours) == 10 and (five_hours["low"] == 1.0).all() and five_hours["block"].nunique() == 1
    assert (r.loc["2025-10-26 03:00":"2025-10-26 06:30", "low"] == 5.0).all()
    assert np.isnan(r["low"].iloc[-1])                                        # last block is 4 hours


def test_committed_dc_cache_covers_2025():
    # data/prices_dc.csv is committed so results reproduce offline: every half-hour has a price.
    r = fetch_dc_prices("2025-01-01", "2026-01-01")
    assert len(r) == 17520 and not r[["low", "high"]].isna().any().any()
    assert (r["block"] >= 0).all()


def test_efa_days_run_from_23_00_to_23_00_local():
    # Winter (GMT): 23:00 UTC on the 14th opens EFA day 15th. Summer (BST): 22:00 UTC is 23:00 local.
    winter = pd.date_range("2025-01-14 22:30", periods=3, freq="30min", tz="UTC")
    assert [str(d) for d in day_keys(winter, efa=True)] == ["2025-01-14", "2025-01-15", "2025-01-15"]
    summer = pd.date_range("2025-07-14 21:30", periods=3, freq="30min", tz="UTC")
    assert [str(d) for d in day_keys(summer, efa=True)] == ["2025-07-14", "2025-07-15", "2025-07-15"]
    s = pd.Series(1.0, index=pd.date_range("2025-01-14 23:00", periods=48, freq="30min", tz="UTC"))
    assert by_day(s, efa=True).ngroups == 1 and by_day(s).ngroups == 2
