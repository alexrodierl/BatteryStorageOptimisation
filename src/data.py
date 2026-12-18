"""
Real day-ahead electricity prices: GB from Elexon, Spain from OMIE.

GB dataset: Market Index Data (MID). Free, no API key.
    https://data.elexon.co.uk/bmrs/api/v1/datasets/MID
Spain: OMIE daily "marginalpdbc" files, the official day-ahead marginal price.
Free, no key. One file per day; EUR/MWh; hourly until 30 September 2025 and
15-minute periods from 1 October 2025.
    https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_YYYYMMDD.1

Usage from other scripts:
    from data import by_day, fetch_prices, prices_for_day
    prices = fetch_prices("2025-01-01", "2026-01-01")     # pandas Series, GBP/MWh
    day = prices_for_day(prices, "2025-06-21")            # one GB calendar day
    for date, day in by_day(prices): ...                  # every GB calendar day

Design notes
------------
* Timestamps are stored in UTC. GB clocks change twice a year, so a London
  calendar day has 46, 48 or 50 half-hours. UTC has no gaps or repeats, which
  makes "is every half-hour present?" a simple question. Converting to London
  time happens only when we pick out a day.
* Only the APXMIDP provider (EPEX) is kept. N2EXMIDP rows are mostly zero
  volume with a price of 0, which is "no trades", not "electricity was free".
* Short gaps (up to MAX_GAP_FILL half-hours) are filled by linear interpolation.
  Longer gaps stay NaN, so a broken day is visible instead of being invented.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.api.typing import SeriesGroupBy

API_URL = "https://data.elexon.co.uk/bmrs/api/v1/datasets/MID"
PROVIDER = "APXMIDP"
CHUNK_DAYS = 7          # days per request; the API limits how much one request may return
MAX_GAP_FILL = 4        # half-hours: fill gaps of up to 2 hours; longer ones stay NaN
TIMEOUT = 60            # seconds per request
FREQ = "30min"
GB_TZ = "Europe/London"

TimeLike = str | pd.Timestamp   # anything pd.Timestamp accepts, e.g. "2025-01-01"

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_PATH = REPO_ROOT / "data" / "prices_gb.csv"

OMIE_URL = "https://www.omie.es/es/file-download"
ES_TZ = "Europe/Madrid"
FREQ_ES = "15min"        # Spain's period since October 2025; earlier hours are repeated
ES_CACHE_PATH = REPO_ROOT / "data" / "prices_es.csv"
OMIE_VERSIONS = range(1, 6)   # file suffixes tried in order: .1 is usual; a few days exist only as .2 or .3


# ---------------------------------------------------------------------------
# 1. Cleaning  (pure function: no network, easy to test)
# ---------------------------------------------------------------------------
def clean_prices(raw: pd.DataFrame, start: TimeLike, end: TimeLike) -> pd.Series:
    """
    Turn raw MID rows into one price per half-hour on a complete UTC grid.

    raw    DataFrame with columns startTime, dataProvider, price, volume
    start  first half-hour wanted (inclusive), anything pd.Timestamp accepts
    end    end of the range (exclusive)

    Returns a Series named 'price' (GBP/MWh) indexed by UTC start time, with
    one entry for every half-hour in [start, end). Gaps longer than
    MAX_GAP_FILL periods are NaN.
    """
    df = raw.copy()
    df["startTime"] = pd.to_datetime(df["startTime"], utc=True)

    # Keep the one provider with real volume, and only periods with trades.
    df = df[(df["dataProvider"] == PROVIDER) & (df["volume"] > 0)]

    # Overlapping download chunks repeat rows: keep the last copy of each.
    df = df.sort_values("startTime").drop_duplicates("startTime", keep="last")

    # Reindex onto the full grid so missing half-hours become explicit NaN.
    grid = pd.date_range(_utc(start), _utc(end), freq=FREQ, inclusive="left", name="startTime")
    s = df.set_index("startTime")["price"].astype(float).reindex(grid)

    # Interpolate short gaps only. limit_area="inside" stops it extending past
    # the first or last real price, where there is nothing to interpolate from.
    s = _fill_short_gaps(s, MAX_GAP_FILL)
    s.name = "price"
    return s


def _fill_short_gaps(s: pd.Series, max_len: int) -> pd.Series:
    """Linearly interpolate runs of NaN no longer than max_len; leave longer runs."""
    is_nan = s.isna()
    run_id = (is_nan != is_nan.shift()).cumsum()           # label each run
    run_len = is_nan.groupby(run_id).transform("sum")       # length of NaN runs
    filled = s.interpolate(method="linear", limit_area="inside")
    return s.where(~is_nan | (run_len > max_len), filled)


def _utc(t: TimeLike) -> pd.Timestamp:
    t = pd.Timestamp(t)
    return t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")


# ---------------------------------------------------------------------------
# 2. Downloading
# ---------------------------------------------------------------------------
def download_raw(start: TimeLike, end: TimeLike) -> pd.DataFrame:
    """Download raw MID rows for [start, end) in CHUNK_DAYS pieces."""
    frames = []
    t = _utc(start)
    end = _utc(end)
    while t < end:
        t_next = min(t + pd.Timedelta(days=CHUNK_DAYS), end)
        params = {"from": t.strftime("%Y-%m-%dT%H:%MZ"),
                  "to": t_next.strftime("%Y-%m-%dT%H:%MZ"),
                  "format": "json"}
        url = f"{API_URL}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(url, timeout=TIMEOUT) as response:   # raises on HTTP errors
            rows = json.load(response)["data"]
        if rows:
            frames.append(pd.DataFrame(rows))
        print(f"  {t:%Y-%m-%d} .. {t_next:%Y-%m-%d}: {len(rows)} rows")
        t = t_next
    if not frames:
        raise RuntimeError(f"Elexon returned no MID data for {start} to {end}")
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------------------
# 3. Cache
# ---------------------------------------------------------------------------
def load_cache(path: Path = CACHE_PATH) -> pd.Series:
    """Read a cached price CSV as a UTC-indexed Series."""
    if not Path(path).exists():
        return pd.Series(dtype=float, name="price",
                         index=pd.DatetimeIndex([], tz="UTC", name="startTime"))
    df = pd.read_csv(path, parse_dates=["startTime"])
    s = df.set_index("startTime")["price"]
    s.index = pd.DatetimeIndex(s.index).tz_convert("UTC")
    return s


def save_cache(s: pd.Series, path: Path = CACHE_PATH) -> None:
    """Write a price Series to the cache CSV, creating the folder if needed."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    s.sort_index().to_frame().to_csv(path, float_format="%.2f")


def fetch_prices(start: TimeLike, end: TimeLike, cache_path: Path = CACHE_PATH,
                 refresh: bool = False) -> pd.Series:
    """
    Half-hourly GB prices (GBP/MWh) for [start, end), UTC index.

    Reads data/prices_gb.csv first; downloads only if some half-hours in the
    range are not in the cache (or refresh=True), then updates the cache.
    A half-hour stored as NaN counts as cached: it was missing at source, and
    downloading again would not fix it.
    """
    def download() -> pd.Series:
        print(f"Downloading MID prices {start} to {end} from Elexon ...")
        return clean_prices(download_raw(start, end), start, end)
    return _cached(start, end, FREQ, cache_path, refresh, download)


def _cached(start: TimeLike, end: TimeLike, freq: str, cache_path: Path, refresh: bool,
            download) -> pd.Series:
    """Serve [start, end) on a `freq` UTC grid from a CSV cache, calling download() for gaps."""
    grid = pd.date_range(_utc(start), _utc(end), freq=freq, inclusive="left", name="startTime")
    cache = load_cache(cache_path)
    if refresh or not grid.isin(cache.index).all():
        fresh = download()
        cache = pd.concat([cache[~cache.index.isin(fresh.index)], fresh]).sort_index()
        save_cache(cache, cache_path)
        print(f"Saved {len(cache)} periods to {cache_path}")
    return cache.reindex(grid)


# ---------------------------------------------------------------------------
# 3b. Spain (OMIE)
# ---------------------------------------------------------------------------
def parse_omie_day(text: str) -> tuple[pd.Timestamp, np.ndarray]:
    """
    Read one marginalpdbc file: lines 'year;month;day;period;price_PT;price_ES;'
    between a 'MARGINALPDBC;' header and a closing '*'. Returns the day and the
    Spanish prices (EUR/MWh) in period order.
    """
    rows = [line.split(";") for line in text.splitlines()
            if line.strip() and line[0].isdigit()]
    if not rows:
        raise ValueError("no price rows in OMIE file")
    year, month, day = (int(rows[0][i]) for i in range(3))
    periods = np.array([int(r[3]) for r in rows])
    if not np.array_equal(periods, np.arange(1, len(rows) + 1)):
        raise ValueError(f"OMIE periods out of order on {year}-{month:02d}-{day:02d}")
    return pd.Timestamp(year, month, day), np.array([float(r[5]) for r in rows])


def omie_day_series(date: pd.Timestamp, prices: np.ndarray) -> pd.Series:
    """
    Put one Spanish day on the 15-minute UTC grid. The day runs from local midnight
    for 23, 24 or 25 elapsed hours; its length tells whether the periods are hours
    (23 to 25 of them) or quarter-hours (92 to 100). Hourly prices are repeated four
    times, which is exact: the price is the same for every quarter of the hour.
    """
    start = pd.Timestamp(date).tz_localize(ES_TZ).tz_convert("UTC")
    end = (pd.Timestamp(date) + pd.Timedelta(days=1)).tz_localize(ES_TZ).tz_convert("UTC")
    grid = pd.date_range(start, end, freq=FREQ_ES, inclusive="left", name="startTime")
    if len(prices) * 4 == len(grid):
        prices = np.repeat(prices, 4)
    elif len(prices) != len(grid):
        raise ValueError(f"{date:%Y-%m-%d}: {len(prices)} periods for a {len(grid) / 4:.0f}-hour day")
    return pd.Series(prices, index=grid, name="price")


def download_omie_day(date: pd.Timestamp) -> str:
    """
    Text of one day's marginalpdbc file: the first of the versions .1, .2, ... that
    exists. Raises the last HTTP error if none does.
    """
    error = None
    for version in OMIE_VERSIONS:
        query = urllib.parse.urlencode({"parents": "marginalpdbc",
                                        "filename": f"marginalpdbc_{date:%Y%m%d}.{version}"})
        try:
            with urllib.request.urlopen(f"{OMIE_URL}?{query}", timeout=TIMEOUT) as response:
                return response.read().decode("latin-1")
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise
            error = err
    raise error


def fetch_prices_es(start: TimeLike, end: TimeLike, cache_path: Path = ES_CACHE_PATH,
                    refresh: bool = False) -> pd.Series:
    """
    Spanish day-ahead prices (EUR/MWh) for the Spanish days in [start, end), on a
    15-minute UTC grid; cached in data/prices_es.csv like the GB prices. A day whose
    file is missing stays NaN.
    """
    def download() -> pd.Series:
        days = pd.date_range(start, end, freq="D", inclusive="left")
        print(f"Downloading {len(days)} OMIE files ...")
        parts = []
        for date in days:
            try:
                parts.append(omie_day_series(*parse_omie_day(download_omie_day(date))))
            except (urllib.error.HTTPError, ValueError) as err:
                print(f"  {date:%Y-%m-%d}: skipped ({err})")
        if not parts:
            raise RuntimeError(f"OMIE returned no prices for {start} to {end}")
        return pd.concat(parts)
    first = pd.Timestamp(start).tz_localize(ES_TZ)
    last = pd.Timestamp(end).tz_localize(ES_TZ)
    return _cached(first, last, FREQ_ES, cache_path, refresh, download)


# ---------------------------------------------------------------------------
# 4. Picking out days
# ---------------------------------------------------------------------------
def by_day(prices: pd.Series, tz: str = GB_TZ) -> SeriesGroupBy:
    """Group prices by local calendar day (GB by default; ES_TZ for Spain)."""
    local = prices.tz_convert(tz)
    return local.groupby(local.index.date)


def prices_for_day(prices: pd.Series, date: TimeLike) -> np.ndarray:
    """
    Prices for one GB calendar day (London time), as a numpy array.

    Usually 48 values; 46 on the day clocks go forward, 50 when they go back.
    Raises ValueError if the day is missing or has unfilled gaps.
    """
    local = prices.tz_convert(GB_TZ)
    day = local[local.index.date == pd.Timestamp(date).date()]
    if day.empty:
        raise ValueError(f"No prices for {date}")
    if day.isna().any():
        raise ValueError(f"{date} has {day.isna().sum()} missing half-hours")
    return day.to_numpy(dtype=float)

