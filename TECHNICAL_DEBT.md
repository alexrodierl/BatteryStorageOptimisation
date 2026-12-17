# Technical debt

Issues worth fixing but not urgent. Remove an entry when it is fixed.

| # | Issue | Why it matters | Fix when |
|---|---|---|---|
| 1 | Battery parameters are module-level constants in `battery_lp.py` | Cannot compare several battery designs in one run (needed for sensitivity analysis) | Stage 4 to 7: move into a `Battery` dataclass passed to `optimise()` |
| 2 | `battery_lp.py` mixes the LP, plotting and the CLI (data loading moved to `data.py` in Stage 3, but the CLI and chart grew) | Will become a large multi-purpose file as stages are added | Stage 4: split into `optimiser.py` and `plotting.py` as set out in `docs/ARCHITECTURE.md`. Needs Alex's agreement first |
| 5 | `optimise()` rounds the solution to 6 decimal places to tidy solver noise | Hides tiny infeasibilities; fine for display, not ideal in the model | When results feed into finance calculations: round only when printing |
| 6 | At negative prices the LP charges and discharges in the same period, wasting energy it is paid to take (10 periods on 2025-03-30) | Physically impossible; overstates profit on negative-price days | Stage 4: binary charge/discharge variable (MILP) or a per-MWh cycling cost |
