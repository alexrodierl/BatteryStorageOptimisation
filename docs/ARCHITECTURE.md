# Architecture

## Current state (Stage 4: degradation cost and a year backtest)

Four modules in `src/`:

| Module | Responsibility |
|---|---|
| `data.py` | Download GB Market Index Data from Elexon, clean it, cache it to `data/prices_gb.csv`, and pick out GB days (`prices_for_day`, `by_day`) |
| `battery_lp.py` | The LP, the baseline, the single-day chart and the command line (parts below) |
| `backtest.py` | Run the LP and the baseline on every day of a year, carrying state of charge; write `results/backtest_<year>.csv`, the monthly chart and the degradation sweep |
| `price_summary.py` | Descriptive statistics for a year of prices, including the daily spread and the count of days on which one cycle pays after wear (`ETA_RT * (p_max - k) > p_min`) |

`battery_lp.py` has these parts:

| Part | Responsibility |
|---|---|
| Constants (`E_MAX`, `P_MAX`, `ETA_RT`, `SOC_0`, `DT`, `DT_GB`, `DEGRADATION_COST`) | Battery, time-step and wear parameters |
| `load_prices(path)` / `SAMPLE_PRICES` / `gb_day(date)` | Price input: a file, the built-in sample day, or one real GB day via `data.py` |
| `next_soc(...)` / `schedule_profit(...)` | The energy balance and the profit accounting, defined once; the LP encodes the same two rules in its matrices |
| `optimise(prices, dt, deg_cost, soc_start, soc_end)` | Builds and solves the linear programme for any number of periods; `soc_end=None` leaves the end of day free |
| `naive_schedule(prices, dt, deg_cost, soc_start)` | Rule-based baseline over the whole battery: full power in the cheapest and dearest periods, in time order, stopping when full or empty. Returns a schedule like `optimise()` |
| `report()` / `plot_schedule()` | Print the schedule and save a chart to `results/` |
| `main()` | Command-line entry point: sample day, price file, `--date` or `--sample-days` |

Data flow:

```
Elexon API ──> data.fetch_prices() ──> data/prices_gb.csv (cache)
                     │
                     ├──> data.prices_for_day() ──> optimise() ──> schedule + profit ──> table, chart
                     │                         └──> naive_schedule() ──> baseline ──┘
                     ├──> data.by_day() ──> backtest.py ──> optimise() + naive_schedule() each day,
                     │                                      charge carried ──> CSV, two charts
                     └──> price_summary.py ──> yearly statistics
```

## Key decisions

- **Linear programming with `scipy.optimize.linprog` (HiGHS solver).** The problem is linear, so LP gives a guaranteed global optimum. scipy is already a dependency, so no extra solver is needed. Revisit (PuLP or cvxpy) only if the constraint matrix becomes hard to read or integer variables are needed.
- **Decision vector stacked as `[c, d, s]`, each of length T.** Keeps the constraint matrix easy to index (`C`, `D`, `S` offsets).
- **Efficiency split equally:** `ETA_C = ETA_D = sqrt(ETA_RT)`. A simplification; real batteries differ slightly.
- **Terminal condition `s_{T-1} = SOC_0`.** Stops the model "selling" energy it started with for free, so each day is self-contained.
- **Degradation as a linear cost per MWh discharged** (`DEGRADATION_COST`, 10 GBP/MWh, an unsourced assumption). It keeps the problem an LP. It also removes simultaneous charge and discharge: doing both while holding `s_t` fixed earns `|p| (1 - ETA_RT)` per MWh charged and now costs `k * ETA_RT`, so it is never optimal while `p_t > -k * ETA_RT / (1 - ETA_RT)` (-90 at k = 10). Below that price it can still happen. A binary variable would rule it out but makes the problem a MILP. The backtest counts such periods so the gap is visible (none in GB 2025 at k = 10).
- **Naive baseline uses the whole battery, in time order.** It marks the `n = ceil(E_MAX / (ETA_C P_MAX dt))` cheapest and dearest periods (keeping pairs with `ETA_D (p_high - k) > p_low / ETA_C`), then simulates the day at full power and stops at full or empty. It does not look ahead, so it wastes periods the LP would not. It pays the same degradation cost. With the end of day free its schedule is feasible for the LP from the same start, so on any one day it cannot beat the LP.
- **Backtest: one day at a time, charge carried, end of day free.** Each day sees only its own prices (day-ahead). It starts with yesterday's charge and may end anywhere, so summing daily profits is exact cash accounting. The year starts empty, so nothing sold was free. Because the two strategies can start a day with different charge, the naive rule can win individual days (82 in 2025) even though it never wins from the same start. A fixed end-of-day target of `SOC_0` was tested and earns less (1.73m against 1.86m GBP in 2025), because it forces a purchase every evening.
- **Days with missing prices are skipped, not interpolated further.** The battery idles and keeps its charge; the CSV flags the day.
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
| `src/battery.py` | Battery parameters as one dataclass (replacing module constants) | 6 to 7 (debt item 1) |
| `src/optimiser.py` | The LP and the baseline, split from `battery_lp.py` (degradation is in; multi-day runs are in `backtest.py`) | when Alex agrees (debt item 2) |
| `src/forecast.py` | Price forecasting | 5 |
| `src/finance.py` | NPV, IRR, payback | 6 |
| `src/plotting.py` | Charts, now in both `battery_lp.py` and `backtest.py` | with `optimiser.py` |
| `data/` | Done: cleaned price CSVs | 3 |

Create each module only when its stage begins.
