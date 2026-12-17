# Architecture

## Current state (Stage 4 starter)

One module, `src/battery_lp.py`, with four parts:

| Part | Responsibility |
|---|---|
| Constants (`E_MAX`, `P_MAX`, `ETA_RT`, `SOC_0`, `DT`) | Battery and time-step parameters |
| `load_prices(path)` / `SAMPLE_PRICES` | Price input: one price per line, or the built-in sample day |
| `optimise(prices)` | Builds and solves the linear programme; returns charge, discharge, state of charge and profit |
| `naive_schedule(prices)` | Rule-based baseline to compare against (to be written by Alex) |
| `main()` | Command-line entry point: runs the model, prints the schedule, saves `schedule.png` |

Data flow:

```
prices (CSV or sample) ──> optimise() ──> schedule + profit ──> printed table, chart
                     └───> naive_schedule() ──> baseline profit ──┘
```

## Key decisions

- **Linear programming with `scipy.optimize.linprog` (HiGHS solver).** The problem is linear, so LP gives a guaranteed global optimum. scipy is already a dependency, so no extra solver is needed. Revisit (PuLP or cvxpy) only if the constraint matrix becomes hard to read or integer variables are needed.
- **Decision vector stacked as `[c, d, s]`, each of length T.** Keeps the constraint matrix easy to index (`C`, `D`, `S` offsets).
- **Efficiency split equally:** `ETA_C = ETA_D = sqrt(ETA_RT)`. A simplification; real batteries differ slightly.
- **Terminal condition `s_{T-1} = SOC_0`.** Stops the model "selling" energy it started with for free, so each day is self-contained.
- **Perfect foresight within a day.** Valid for day-ahead trading, where prices are known before commitment.

## Planned structure

As stages in `docs/PLAN.md` are built, split `battery_lp.py` by responsibility rather than letting it grow:

| Planned module | Responsibility | Stage |
|---|---|---|
| `src/data.py` | Download and load historical prices (Elexon, OMIE) into pandas | 3 |
| `src/battery.py` | Battery parameters as one dataclass (replacing module constants) | 3 to 4 |
| `src/optimiser.py` | The LP, and later degradation and multi-day runs | 4 |
| `src/forecast.py` | Price forecasting | 5 |
| `src/finance.py` | NPV, IRR, payback | 6 |
| `src/plotting.py` | Charts | when a second chart is needed |
| `data/` | Downloaded CSVs (raw data git-ignored if large) | 3 |

Create each module only when its stage begins.
