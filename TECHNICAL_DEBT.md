# Technical debt

Issues worth fixing but not urgent. Remove an entry when it is fixed.

| # | Issue | Why it matters | Fix when |
|---|---|---|---|
| 1 | Battery parameters are module-level constants in `battery_lp.py` (`deg_cost`, `soc_start` and `soc_end` are now keyword arguments, the rest are not) | Cannot compare several battery designs in one run (needed for sensitivity analysis) | Stage 6 to 7: move into a `Battery` dataclass passed to `optimise()`, `naive_schedule()` and `run_backtest()` |
| 2 | `battery_lp.py` mixes the LP, the baseline, plotting and the CLI; `backtest.py` now has its own two charts too | Charts live in two modules; `battery_lp.py` keeps growing | Next stage: split into `optimiser.py` and `plotting.py` as set out in `docs/ARCHITECTURE.md`. Needs Alex's agreement first |
| 5 | `optimise()` rounds the solution to 6 decimal places to tidy solver noise | Hides tiny infeasibilities; fine for display, not ideal in the model | When results feed into finance calculations: round only when printing |
| 6 | The degradation cost stops simultaneous charge and discharge only when `p_t > -k * ETA_RT / (1 - ETA_RT)` (-90 GBP/MWh at k = 10). GB 2025 has none at k = 10 but 5 periods at k = 5 and 176 at k = 0 | A lower k, another year or Spain could bring it back and overstate profit on deeply negative days | If `lp_simultaneous_periods` in a backtest is not zero: add a binary charge/discharge variable with `scipy.optimize.milp` |
| 7 | Each backtest day ends with a free state of charge that has no value, so the LP sells everything by midnight. The naive rule carries cheap evening energy into the next morning by accident and beats the LP on 82 days of 2025 | Understates the LP (and so the investment case) | Stage 5: value stored energy at a forecast price, or optimise over two days once the next day's prices are known |
| 8 | `DEGRADATION_COST = 10` GBP/MWh is an assumption, not a sourced figure | LP annual profit falls by about 52,000 GBP per 1 GBP/MWh (2025 sweep, 0 to 20) | Stage 6: take a figure from cell cost and cycle life in a published report |
