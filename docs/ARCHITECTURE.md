# Architecture

## Current state (Stage 3: real GB prices)

Three modules in `src/`:

| Module | Responsibility |
|---|---|
| `data.py` | Download GB Market Index Data from Elexon, clean it, cache it to `data/prices_gb.csv`, and pick out one GB day |
| `battery_lp.py` | The LP, the baseline, the chart and the command line (parts below) |
| `price_summary.py` | Descriptive statistics for a year of prices, including the daily spread and the count of days on which one cycle pays (`p_max * ETA_RT > p_min`) |

`battery_lp.py` has these parts:

| Part | Responsibility |
|---|---|
| Constants (`E_MAX`, `P_MAX`, `ETA_RT`, `SOC_0`, `DT`, `DT_GB`) | Battery and time-step parameters |
| `load_prices(path)` / `SAMPLE_PRICES` / `gb_day(date)` | Price input: a file, the built-in sample day, or one real GB day via `data.py` |
| `optimise(prices, dt)` | Builds and solves the linear programme for any number of periods of length `dt` hours |
| `naive_schedule(prices, dt)` | Rule-based baseline: one balanced 50 MWh cycle, buying in the cheapest periods and selling in the dearest |
| `report()` / `plot_schedule()` | Print the schedule and save a chart to `results/` |
| `main()` | Command-line entry point: sample day, price file, `--date` or `--sample-days` |

Data flow:

```
Elexon API ──> data.fetch_prices() ──> data/prices_gb.csv (cache)
                     │
                     ├──> data.prices_for_day() ──> optimise() ──> schedule + profit ──> table, chart
                     │                         └──> naive_schedule() ──> baseline ──┘
                     └──> price_summary.py ──> yearly statistics
```

## Key decisions

- **Linear programming with `scipy.optimize.linprog` (HiGHS solver).** The problem is linear, so LP gives a guaranteed global optimum. scipy is already a dependency, so no extra solver is needed. Revisit (PuLP or cvxpy) only if the constraint matrix becomes hard to read or integer variables are needed.
- **Decision vector stacked as `[c, d, s]`, each of length T.** Keeps the constraint matrix easy to index (`C`, `D`, `S` offsets).
- **Efficiency split equally:** `ETA_C = ETA_D = sqrt(ETA_RT)`. A simplification; real batteries differ slightly.
- **Terminal condition `s_{T-1} = SOC_0`.** Stops the model "selling" energy it started with for free, so each day is self-contained.
- **Naive baseline cycles `min(SOC_0, E_MAX - SOC_0)` MWh, not a full battery.** From a half-full start a full cycle breaks `0 <= s_t <= E_MAX` in one order or the other. A balanced cycle of half the capacity is feasible in any order and ends at `SOC_0`, so its profit is comparable with the LP's. Each cheapest/dearest pair trades only if `ETA_RT * p_high > p_low`.
- **Perfect foresight within a day.** Valid for day-ahead trading, where prices are known before commitment.
- **Period length `dt` is a parameter of `optimise()`.** The sample day is hourly; GB data is half-hourly. A GB day has 46, 48 or 50 periods because of clock changes, so nothing assumes a fixed `T`.
- **Price data: Elexon Market Index Data (MID), `APXMIDP` provider only.** True GB day-ahead auction prices are paid data; MID is the standard free substitute. `N2EXMIDP` rows are zero-volume and dropped, as are any zero-volume periods.
- **Prices stored in UTC, days selected in London time.** UTC has no repeated or missing hours, so gaps are easy to detect.
- **Gap filling:** linear interpolation for gaps of up to 2 hours; longer gaps stay NaN and `prices_for_day()` refuses such days rather than optimising invented prices.
- **Cleaned prices are committed** in `data/prices_gb.csv` (about 0.56 MB a year) so results reproduce without network access. Raw API responses are not kept.
- **Download with the standard library (`urllib`)**, not `requests`, so no new dependency. `pandas` is now a runtime dependency for time-series handling.

## Planned structure

As stages in `docs/PLAN.md` are built, split `battery_lp.py` by responsibility rather than letting it grow:

| Planned module | Responsibility | Stage |
|---|---|---|
| `src/data.py` | Done for Elexon (GB). Add OMIE (Spain) here | 3 |
| `src/battery.py` | Battery parameters as one dataclass (replacing module constants) | 3 to 4 |
| `src/optimiser.py` | The LP, and later degradation and multi-day runs | 4 |
| `src/forecast.py` | Price forecasting | 5 |
| `src/finance.py` | NPV, IRR, payback | 6 |
| `src/plotting.py` | Charts | when a second chart is needed |
| `data/` | Done: cleaned price CSVs | 3 |

Create each module only when its stage begins.
