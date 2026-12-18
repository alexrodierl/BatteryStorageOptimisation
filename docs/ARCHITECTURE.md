# Architecture

## Current state (Stage 10: trustworthy headline results)

Sixteen modules in `src/`, a dashboard in `app/`, and every assumption in `config/assumptions.toml`:

| Module | Responsibility |
|---|---|
| `config.py` | The one reader of `config/assumptions.toml`: checks that every entry has a value, unit, status and source, and returns the values of a section (`load_section`) |
| `data.py` | Download GB Market Index Data from Elexon, Spanish OMIE day-ahead files and GB Dynamic Containment clearing prices from NESO (`fetch_dc_prices`, spread from EFA blocks onto half-hours by `reserve_on_grid`), clean them, cache them (`data/prices_gb.csv`, `data/prices_es.csv`, `data/prices_dc.csv`), and pick out local days (`prices_for_day`, `by_day` with a time zone), or EFA days, 23:00 to 23:00, for stacking (`efa=True`) |
| `battery.py` | The `Battery` dataclass (power, energy, efficiency) and `DEFAULT_BATTERY`, read from `[battery]` in the config and passed to every model |
| `optimiser.py` | The LP (arbitrage, or arbitrage stacked with frequency response), its MILP fallback and the rule-based baseline (parts below). Every schedule in the project comes from here |
| `battery_lp.py` | The command line for single days: the built-in sample day, a price file, `--date` or `--sample-days`; prints the schedule and saves its chart |
| `plotting.py` | Every chart, drawn on a matplotlib `Figure` (no pyplot state), saved by one `_save` at one `DPI`; also `RESULTS`, the output folder. Imports no model module, so any module can draw without a cycle |
| `backtest.py` | Run a strategy day by day over a year, carrying state of charge (`schedule_year`), settle it at the real prices (`daily_summary`), compare the LP with the baseline (`run_backtest`) and value charge left at midnight (`next_day_value`, `end_of_day_comparison`); write `results/backtest_<year>.csv`, the monthly chart and the degradation sweep |
| `forecast.py` | Forecast prices from information known at the time: naive (same time last week) and an OLS regression (`PriceRegression`) for a given horizon in days; MAE and RMSE; select local days (`between`, `year`); the regression refitted monthly on a rolling window (`rolling_forecast`, reported for comparison). Every function takes a time zone, and the slot-of-day effects follow the data's period length, so GB half-hours and Spanish quarter-hours use one model |
| `finance.py` | Load investment assumptions from `config/assumptions.toml`, build cash flows (capex, fixed O&M, capacity fade, augmentation), and compute NPV, IRR, payback, LCOS and the NPV distribution over Monte Carlo revenue paths |
| `sensitivity.py` | A `Scenario` (design, wear charge, volatility, strategy, DC price factor, traded year) to annual trading (`annual_trading`, cached); the DC price plan (`reserve_plan`); tornado of NPV against six inputs, break-even capex and break-even average daily spread (volatility scaled about each day's mean), the break-even curve, and each input that is still a guess moved by ±25 % for every case (`guess_table`, `results/guesses_2025.csv`) |
| `markets.py` | GB against Spain for 2025: the same battery, LP (perfect foresight and on each market's own regression forecast) and baseline, and the investment case for each market |
| `stacking.py` | Stage 9: GB 2025 with Dynamic Containment stacked on arbitrage; revenue by source, NPV, IRR, break-even capex, the DC-only lower bound and DC prices at 75 % and 50 %; chart and CSV |
| `robustness.py` | Stage 10: every case run on 2024 as well as 2025 (`year_table`: NPV, IRR, break-even capex and spread; `results/years.csv`), and the price-level Monte Carlo: level factors (spread and DC) from 365-day windows of 2024 to 2025, revenue re-optimised at those levels, P(NPV > 0) for arbitrage only and stacked |
| `uncertainty.py` | Forecast-then-optimise against perfect foresight (value of perfect information) and the block-bootstrap Monte Carlo of annual profit, with its histogram |
| `price_summary.py` | Descriptive statistics for a year of prices, including the daily spread and the count of days on which one cycle pays after wear (`eta_rt * (p_max - k) > p_min`) |
| `rebuild.py` | Empty `results/` and run every script in order: `python src/rebuild.py` rebuilds all results and charts |

| Outside `src/` | Responsibility |
|---|---|
| `app/dashboard.py` | Streamlit page: sliders for the design and capex, arbitrage only or stacked with DC, perfect foresight or forecast; live revenue (by source), NPV, IRR and payback; one day's schedule, with the reserve and its state-of-charge band when stacked; the static charts from `results/`. Holds no model logic |
| `.github/workflows/tests.yml` | Runs `python -m pytest` on Python 3.13 for every pull request and every push to `main` |

`optimiser.py` has these parts:

| Part | Responsibility |
|---|---|
| Constants (`DT`, `DT_GB`, `DEGRADATION_COST`, `RESERVE_DURATION_H`, `SIMULTANEOUS_TOL`) | Time steps, the wear charge and DC delivery duration read from the config, and the tolerance for simultaneous charge and discharge |
| `next_soc(...)` / `schedule_profit(...)` | The energy balance and the profit accounting, defined once; the LP encodes the same two rules in its matrices |
| `optimise(prices, dt, deg_cost, soc_start, soc_end, terminal_value)` | Solves the linear programme for any number of periods; `soc_end=None` leaves the end of day free, `terminal_value` (GBP per MWh) values the charge left at the end |
| `stored_energy_value(prices, dt, deg_cost, soc)` | Shadow price of charge at the start of a day: the dual value of the first energy-balance row |
| `_solve(...)` / `_exclusive(...)` | Builds the LP matrices and calls HiGHS; shared by the functions above and below so the LP (and its energy balance) is written once. With a `Reserve` it adds `r_low`, `r_high` columns and the rows below. If the answer charges and discharges in one period, `_exclusive` re-solves it as a MILP with one binary per period |
| `Reserve` / `optimise_stacked(prices, reserve, ...)` / `reserve_revenue(...)` | One day of DC prices and rules; the stacked LP; the one availability-payment rule |
| `reserve_power_rows` / `block_rows` | `d + r_low <= P`, `c + r_high <= P`; reserve constant within an EFA block |
| `reserve_headroom(...)` | State-of-charge headroom for the reserve: four rows per period (energy and room, at both ends). `Reserve(headroom=False)` runs the relaxation without them, used only to measure their cost |
| `headroom_band(r_low, r_high, ...)` | The lowest and highest state of charge a reserve allows, from the same per-MW energy and room as `reserve_headroom`; used to draw the band in the dashboard |
| `naive_schedule(prices, dt, deg_cost, soc_start)` | Rule-based baseline over the whole battery: full power in the cheapest and dearest periods, in time order, stopping when full or empty. Returns a schedule like `optimise()` |

Data flow:

```
Elexon API ──> data.fetch_prices() ──> data/prices_gb.csv (cache, 2023 to 2025)
                     │
                     ├──> data.prices_for_day() ──> optimise() ──> schedule + profit ──> table, chart
                     │                         └──> naive_schedule() ──> baseline ──┘
                     ├──> forecast.py ──> naive and regression forecasts, MAE, chart
                     │         │
                     ├──> backtest.schedule_year(plan = real prices or a forecast,
                     │                           stored_value from next_day_value())
                     │         └──> daily_summary() at real prices ──> backtest.py: CSV, two charts
                     │                                             └──> uncertainty.py: value of
                     │                                                  information, Monte Carlo, histogram
                     │                                                        └──> finance.py (+ config/
                     │                                                             assumptions.toml): NPV,
                     │                                                             IRR, LCOS, P(NPV > 0)
                     │                                                             └──> sensitivity.py:
                     │                                                                  tornado, break-evens
OMIE files ──> data.fetch_prices_es() ──> data/prices_es.csv ──> markets.py: GB against Spain
NESO EAC results ──> data.fetch_dc_prices() ──> data/prices_dc.csv ──> sensitivity.annual_trading(reserve_factor)
                                                                   ├──> stacking.py: revenue by source, NPV
                                                                   └──> robustness.py: level factors, NPV at 2024 to 2025 levels
                     └──> price_summary.py ──> yearly statistics

config/assumptions.toml ──> config.py ──> battery.py, optimiser.py, finance.py, markets.py
rebuild.py ──> every script above, in order ──> results/
app/dashboard.py ──> optimise(), optimise_stacked(), headroom_band(), sensitivity.annual_trading(), finance.returns(), results/*.png
every script ──> plotting.py ──> results/*.png
```

## Key decisions

- **Linear programming with `scipy.optimize.linprog` (HiGHS solver).** The problem is linear, so LP gives a guaranteed global optimum. scipy is already a dependency, so no extra solver is needed. The one integer variable needed (no simultaneous charge and discharge) uses `scipy.optimize.milp`, also HiGHS, only on days where the LP does both. Revisit (PuLP or cvxpy) only if the constraint matrix becomes hard to read.
- **Decision vector stacked as `[c, d, s]`, each of length T.** Keeps the constraint matrix easy to index (`C`, `D`, `S` offsets).
- **Efficiency split equally:** `eta_c = eta_d = sqrt(eta_rt)`. A simplification; real batteries differ slightly.
- **Terminal condition `s_{T-1} = soc_0`.** Stops the model "selling" energy it started with for free, so each day is self-contained.
- **Degradation as a linear cost per MWh discharged** (`DEGRADATION_COST`, 12.3 GBP/MWh, derived in the config from energy capex and PNNL's LFP cycle life: the cost of the capacity one MWh of discharge uses up). It keeps the problem an LP. It also removes simultaneous charge and discharge: doing both while holding `s_t` fixed earns `|p| (1 - eta_rt)` per MWh charged and now costs `k * eta_rt`, so it is never optimal while `p_t > -k * eta_rt / (1 - eta_rt)` (-111 at k = 12.3). Below that price it can still happen, so `_solve` checks the LP's answer and, only if some period does both, re-solves the day with `scipy.optimize.milp` and one binary per period (charge or discharge, not both). The LP stays the fast path, so results where nothing burns are unchanged byte for byte; at the base wear charge no 2025 schedule needs the MILP, but the wear sweep (k = 0 and 5) does. `stored_energy_value` reads LP duals, so it always uses the LP.
- **Naive baseline uses the whole battery, in time order.** It marks the `n = ceil(energy_mwh / (eta_c power_mw dt))` cheapest and dearest periods (keeping pairs with `eta_d (p_high - k) > p_low / eta_c`), then simulates the day at full power and stops at full or empty. It does not look ahead, so it wastes periods the LP would not. It pays the same degradation cost. With the end of day free its schedule is feasible for the LP from the same start, so on any one day it cannot beat the LP.
- **Backtest: one day at a time, charge carried, end of day free.** Each day sees only its own prices (day-ahead). It starts with yesterday's charge and may end anywhere, so summing daily profits is exact cash accounting. The year starts empty, so nothing sold was free. Because the two strategies can start a day with different charge, the naive rule can win individual days (82 in 2025) even though it never wins from the same start. A fixed end-of-day target of `soc_0` (half full) was tested and earns less (1.73m against 1.86m GBP in 2025), because it forces a purchase every evening.
- **A strategy is a per-period schedule; money is settled separately.** `schedule_year()` produces charge, discharge and state of charge per half-hour; `daily_summary()` pays it the real prices with `schedule_profit()`, the one accounting rule. Planning prices and settlement prices can therefore differ (a forecast plan, paid at real prices), and the Monte Carlo re-prices the same schedule without re-optimising.
- **No value on charge left at midnight by default.** `terminal_value` and `stored_energy_value()` support one, and `end_of_day_comparison()` tests it. The right value is the shadow price of charge at the start of the next day (about the next day's cheapest useful price divided by `eta_c`), not the mean price times efficiency. It must come from a two-day-ahead forecast. In 2025 that forecast value lowers profit by 47,000 GBP; even the real next-day value adds only 22,000 GBP (1.2 %), so the default stays at zero.
- **Forecasts respect the information set.** A forecast `h` days ahead uses prices up to the end of day `D - h` only. Lags are in elapsed (UTC) time, and on a 25-hour day a 24-hour lag that would land inside the unknown day falls back one more day. A test changes every unknown price and checks the forecast does not move.
- **Regression by `numpy.linalg.lstsq`**, not statsmodels or scikit-learn: ordinary least squares with dummy columns needs nothing else. Two out-of-sample checks: fit January to September 2025 and test October to December, and fit 2024 and test all of 2025. The 2024 fit drives the trading results, because a forecast for every 2025 day cannot come from a model fitted on part of 2025. A monthly refit on the last 365 days (`rolling_forecast`) was tested in Stage 10: it removes the level bias (mean error +2.26 to -0.96 GBP/MWh) but raises MAE (18.95 to 19.20 in GB, 16.01 to 16.15 in Spain) and lowers GB forecast trading profit by 11 %, so the fit-once model stays.
- **Forecast-then-optimise is a commitment model.** The LP plans on the forecast and the schedule is paid the real prices. This is the case of committing a physical position before prices clear; a price-taking auction bid would instead earn the perfect-foresight result.
- **`uncertainty.py` is its own module.** It needs both the forecasts and the backtest; `backtest.py` already imports `forecast.py` (for the midnight value), so putting this evaluation in either would mix responsibilities or create a circular import.
- **Monte Carlo by block bootstrap of out-of-sample errors, schedule held fixed.** Whole weeks of 2025 forecast errors are resampled, starting at UTC midnight, keeping each error's time of day and multi-day persistence. Because the schedule was fixed before prices were known, a simulated year needs only `schedule_profit()` at the simulated prices, not 365 new LPs. It shows settlement risk around 2025's price level, not the risk of a different price level; `robustness.py` covers that.
- **Every assumption in one TOML file, read through `config.py`.** The reference battery, the LP's wear charge, the investment case and the exchange rate each carry a value, unit, status (sourced, derived or guess) and source, so a reader can see which numbers are checked. `Battery` has no defaults in code. `config.py` refuses an entry without a unit, status or source. Analysis settings (tornado ranges, slider ranges, Monte Carlo size) stay as named constants in the module that uses them: they choose what to test, not what is assumed about the world. Read with `tomllib` (Python 3.11+), so no new dependency.
- **Wear is counted once.** The LP's `DEGRADATION_COST` is a dispatch penalty; the finance model takes revenue before it and counts wear as capacity fade plus augmentation.
- **Revenue scales with usable capacity** (fade, then restored by augmentation) instead of re-running the LP with a smaller battery each year. A 2-hour battery's arbitrage is limited by energy, so this is close, and it keeps the finance model independent of the optimiser.
- **Real terms throughout.** Revenue and costs are in today's GBP and the discount rate is real, so inflation is not modelled.
- **Price-level risk from whole years of history, re-optimised.** `robustness.py` draws a 365-day window of 2024 to 2025 and scales 2025's daily spreads (and DC prices) by the window's mean relative to 2025, both from the same window so their correlation is kept. Revenue is re-optimised at three levels per axis and interpolated linearly (within 0.3 % of a direct run at the 2025 level), so a draw costs no LP. A module of its own because it needs `sensitivity.py` (scenarios) and `finance.py` (paths), and `sensitivity.py` already imports `uncertainty.py`.
- **The traded year is a `Scenario` field.** `Scenario(year=2024)` trades 2024 on its own prices and DC prices with the forecast fitted on 2023 (`uncertainty.plans(test_year=...)`), so the break-evens and finance run on any year without new code. GB 2023 prices are cached only to fit that forecast. The break-even spread is searched below the year's own spreads when NPV is already positive there (stacked with perfect foresight in 2025).
- **Two views of revenue risk for P(NPV > 0):** independent draws each year (bad years average out) and one draw repeated for the life (a lasting shift).
- **One `Battery` value instead of module constants** (debt item 1). Every model takes `battery=DEFAULT_BATTERY`, so the sensitivity analysis can run 1-, 2- and 4-hour or 85 to 95 % efficient designs side by side. `optimise()` defaults to starting half full of the battery it is given (`soc_start=None`) and ending where it started (`soc_end="start"`).
- **Volatility as a spread multiplier.** `p' = m_D + f (p - m_D)` keeps each day's mean price and shape and multiplies every daily spread by `f`. It answers "how much bigger would spreads need to be", with 2025's pattern held fixed; it is a stylised scenario, not a forecast of a future year.
- **Break-even capex solved exactly.** NPV is linear in a common capex scale (capex, O&M as a share of capex, augmentation), so `brentq` on the scale gives the capex at NPV = 0.
- **Stacking in the same LP, not a second model.** Frequency response is added as two more variable blocks in `_solve`, so the energy balance stays in one place and `optimise()` is unchanged when no reserve is given (the reserve columns exist only then, so earlier results reproduce byte for byte). Two products, DC Low and DC High, because they need opposite headroom (energy in store against empty room) and clear at different prices.
- **Reserve takes power conservatively.** `d + r_low <= P` and `c + r_high <= P`: a battery that is charging could also answer a low-frequency call by stopping, so this slightly understates what it can offer, but it keeps each product's power separate and easy to check.
- **Headroom checked at both ends of each period.** Charge moves linearly within a period, so its extremes are `s_{t-1}` and `s_t`; four linear rows per period cover every moment; at t = 0 the known `s_{-1}` moves to the right-hand side. `stacking.py` also reports DC alone (feasible with half charge at τ = 0.25 h) as a floor, and the revenue the headroom costs against the relaxation without it.
- **Stacking runs on EFA days.** DC is bought in EFA blocks, and block 1 runs 23:00 to 03:00 local time, so a calendar-day LP would split it across two days that could hold different reserve. With a reserve the backtest groups periods by EFA day (23:00 to 23:00 local, `data.day_keys(efa=True)`), so every block lies inside one LP and holds one level. The regression forecast and the DC prices are cut the same way. Arbitrage-only runs keep calendar days, so their results are unchanged.
- **DC forecast by persistence.** The forecasting strategy plans on yesterday's DC price for the same half-hour (`forecast.lagged`, which respects the information set on clock-change days); the block boundaries are known in advance. DC prices change slowly from day to day, and the regression for power prices is not needed for a block price.
- **The DC price factor is a `Scenario` field** (`reserve_factor`, 0 = arbitrage only), so the existing `project_npv` and `break_even_capex` give the stacked break-even and the DC price sensitivity without new finance code. A fixed revenue's break-even (DC alone) is solved in closed form, `s* = 1 + NPV / K`.
- **Spain on a 15-minute grid.** OMIE switched from hourly to quarter-hourly periods on 1 October 2025. Hourly prices are repeated four times, which is exact (the price is the same for each quarter), so one `dt = 0.25` serves the whole year. Days follow `Europe/Madrid`. Prices are converted to GBP at one assumed rate from the config.
- **Days with missing prices are skipped, not interpolated further.** The battery idles and keeps its charge; the CSV flags the day.
- **Perfect foresight within a day.** Valid for day-ahead trading, where prices are known before commitment.
- **Period length `dt` is a parameter of `optimise()`.** The sample day is hourly; GB data is half-hourly. A GB day has 46, 48 or 50 periods because of clock changes, so nothing assumes a fixed `T`.
- **Price data: Elexon Market Index Data (MID), `APXMIDP` provider only.** True GB day-ahead auction prices are paid data; MID is the standard free substitute. `N2EXMIDP` rows are zero-volume and dropped, as are any zero-volume periods.
- **Prices stored in UTC, days selected in London time.** UTC has no repeated or missing hours, so gaps are easy to detect.
- **Gap filling:** linear interpolation for gaps of up to 2 hours; longer gaps stay NaN and `prices_for_day()` refuses such days rather than optimising invented prices.
- **Cleaned prices are committed** in `data/prices_gb.csv` (about 0.56 MB a year; 2024 is there to fit the forecasts) so results reproduce without network access. Raw API responses are not kept.
- **Download with the standard library (`urllib`)**, not `requests`, so no new dependency. NESO's portal is a CKAN site; one SQL query per financial-year resource selects DC Low and DC High, so no client library is needed. `pandas` is now a runtime dependency for time-series handling.
- **Streamlit for the dashboard** (the one dependency beyond the scientific stack). It turns a Python script into an interactive page with sliders and caching in about 100 lines, with no web code; the alternatives (Dash, a Flask page) need callbacks or HTML. It is only imported by `app/dashboard.py`, and its tests skip if it is missing. The dashboard reuses the models; it never re-implements one. Slow charts (Monte Carlo, tornado) are shown from `results/` instead of recomputed.
- **Pinned dependencies** in `requirements.txt`, so `python src/rebuild.py` reproduces the committed results byte for byte (checked in a fresh virtual environment). Tested on Python 3.13; CI uses the same version.
- **The LP, the command line and the charts are three modules** (Stage 10, debt 2). `optimiser.py` holds only the model; `battery_lp.py` keeps its name because the documented commands run it; `plotting.py` holds every chart. A plain `Figure` saves the same PNG bytes as pyplot, so the split reproduces every committed chart byte for byte.
- **`rebuild.py` runs each script as a subprocess** rather than importing their `main()` functions, so every script runs exactly as from the command line (its own arguments and caches) and one failure stops the rebuild with the script's name.

## Planned structure

Nothing is planned beyond the modules above. Add a module only when a new responsibility needs one; keep model code out of `plotting.py` and charts out of the model modules.
