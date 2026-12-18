# Technical debt

Issues worth fixing but not urgent. Remove an entry when it is fixed.

| # | Issue | Why it matters | Fix when |
|---|---|---|---|
| 1 | Battery parameters are module-level constants in `battery_lp.py` (`deg_cost`, `soc_start` and `soc_end` are now keyword arguments, the rest are not) | Cannot compare several battery designs in one run (needed for sensitivity analysis) | Stage 6 to 7: move into a `Battery` dataclass passed to `optimise()`, `naive_schedule()` and `run_backtest()` |
| 2 | `battery_lp.py` mixes the LP, the baseline, plotting and the CLI; `backtest.py`, `forecast.py` and `uncertainty.py` each have their own charts too | Charts live in four modules; `battery_lp.py` keeps growing | Next stage: split into `optimiser.py` and `plotting.py` as set out in `docs/ARCHITECTURE.md`. Needs Alex's agreement first |
| 5 | `optimise()` rounds the solution to 6 decimal places to tidy solver noise | Hides tiny infeasibilities; fine for display, not ideal in the model | When results feed into finance calculations: round only when printing |
| 6 | The degradation cost stops simultaneous charge and discharge only when `p_t > -k * ETA_RT / (1 - ETA_RT)` (-90 GBP/MWh at k = 10). GB 2025 has none at k = 10 but 5 periods at k = 5 and 176 at k = 0 | A lower k, another year or Spain could bring it back and overstate profit on deeply negative days | If `lp_simultaneous_periods` in a backtest is not zero: add a binary charge/discharge variable with `scipy.optimize.milp` |
| 8 | `DEGRADATION_COST = 10` GBP/MWh is an assumption, not a sourced figure | LP annual profit falls by about 52,000 GBP per 1 GBP/MWh (2025 sweep, 0 to 20) | Stage 6: take a figure from cell cost and cycle life in a published report |
| 9 | The regression is fitted once on 2024 and never refitted; 2025 prices ran higher (mean error +2.28 GBP/MWh) | A level bias the model never corrects; a real operator would refit | Stage 7 or when Spain is added: refit on a rolling window (for example the last 365 days) each month and compare MAE |
| 10 | The Monte Carlo resamples 2025 errors around 2025 forecasts, so the price level and volatility are fixed at 2025's | The 5th to 95th percentile range (0.92m to 1.22m) understates investment risk from gas prices or new storage capacity | Stage 6 to 7: simulate the level as well, for example by bootstrapping whole years or scaling spreads, before computing an NPV distribution |
| 11 | Lags are in elapsed (UTC) time, so in the week after a clock change "same time last week" is one local hour out | Slightly worse forecasts on two weeks a year | If forecasts are refined: build lags on local clock time, handling the 46- and 50-period days |
