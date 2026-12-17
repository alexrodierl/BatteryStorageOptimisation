# Technical debt

Issues worth fixing but not urgent. Remove an entry when it is fixed.

| # | Issue | Why it matters | Fix when |
|---|---|---|---|
| 1 | Battery parameters are module-level constants in `battery_lp.py` | Cannot compare several battery designs in one run (needed for sensitivity analysis) | Stage 4 to 7: move into a `Battery` dataclass passed to `optimise()` |
| 2 | `battery_lp.py` mixes data loading, optimisation, plotting and the CLI | Will become a large multi-purpose file as stages are added | Stage 3: split as set out in `docs/ARCHITECTURE.md` |
| 3 | `main()` saves `schedule.png` to the current working directory | Output location depends on where the script is run from | When plotting moves to its own module: save to `results/` |
| 4 | `SAMPLE_PRICES` are invented | Results are illustrative only | Stage 3: replace with a real day from Elexon |
| 5 | `optimise()` rounds the solution to 6 decimal places to tidy solver noise | Hides tiny infeasibilities; fine for display, not ideal in the model | When results feed into finance calculations: round only when printing |
