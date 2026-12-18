# CLAUDE.md

Standing instructions for anyone (human or Claude) working in this repository.

## Project overview

A Python research project: a linear-programming model that schedules a grid-scale battery against day-ahead electricity prices (GB and Spain), then evaluates whether the battery is a worthwhile investment. The full staged plan is in `docs/PLAN.md`; how the code fits together is in `docs/ARCHITECTURE.md`.

The owner, Alex, no longer writes code in this repository: implement everything a task asks for in full, and leave no function for the owner to write.

## Directory structure

```
CLAUDE.md              these rules
README.md              what the project does and how to run it
TECHNICAL_DEBT.md      known issues worth fixing later
pyproject.toml         pytest configuration
requirements.txt       runtime and test dependencies, pinned
.github/workflows/     CI: the tests on every pull request
config/
  assumptions.toml     every model assumption, each with unit, source and status
app/
  dashboard.py         Streamlit dashboard (no model logic; calls src/)
docs/
  PLAN.md              research plan, stages and maths
  ARCHITECTURE.md      modules, data flow, key decisions
  REPORT.md            the research write-up
  dashboard.png        screenshot of app/dashboard.py for the README
src/                   all model code
data/                  cleaned price CSVs: GB, Spain and GB Dynamic Containment (cache written by src/data.py)
tests/                 pytest tests, one test file per module in src/ and app/
results/               charts and outputs referenced from README or docs
```

Add new folders only when there is code to put in them. Planned additions (extra modules in `src/`) are listed in `docs/ARCHITECTURE.md`.

## Commands

```bash
pip install -r requirements.txt
python src/battery_lp.py              # run the model (src/optimiser.py) on the built-in sample day
python src/battery_lp.py prices.csv   # run on a price file (one price per line)
python src/battery_lp.py --date 2025-06-21   # run on one real GB day
python src/battery_lp.py --sample-days       # five chosen 2025 days, charts in results/
python src/backtest.py                # every 2025 day, LP against the baseline, results/
python src/backtest.py 2024           # the same for every 2024 day
python src/forecast.py                # fit forecasts on 2024, MAE on 2025, results/
python src/uncertainty.py             # forecast-then-optimise and Monte Carlo, results/
python src/finance.py                 # NPV, IRR, payback, LCOS, P(NPV > 0), results/
python src/sensitivity.py             # tornado chart and break-even capex and spread, results/
python src/markets.py                 # GB against Spain, 2025, perfect foresight and forecast, results/
python src/stacking.py                # arbitrage plus Dynamic Containment, revenue by source, NPV, results/
python src/robustness.py              # 2024 against 2025, and P(NPV > 0) at 2024 to 2025 price levels, results/
python src/price_summary.py           # statistics for a year of GB prices
python src/rebuild.py                 # empty results/ and rebuild every result and chart (about 4 minutes)
streamlit run app/dashboard.py        # interactive dashboard in the browser
python -m pytest                      # run all tests
```

## Coding conventions

- Python 3.11+ (for `tomllib`), British English in comments and docs.
- `snake_case` for functions and variables, `UPPER_CASE` for module-level constants.
- Every physical or financial constant has a name and a unit in a comment (`DT_GB = 0.5  # hours`). No unexplained numbers in formulas.
- Every model assumption (battery design, wear charge, finance, exchange rate) lives in `config/assumptions.toml` with a unit, a source and a status (`sourced`, `derived` or `guess`), and is read through `src/config.py`. Never present a guess as a sourced figure. Analysis settings (test ranges, sample sizes) stay as named constants in the module that uses them.
- Use type hints on public functions.
- Docstrings explain the maths and the non-obvious; do not document the obvious.
- Imports: standard library, then third-party, then local, each group separated by a blank line.
- Errors: raise with a clear message (for example, an infeasible LP raises `RuntimeError` with the solver's message). Never fail silently.
- Do not add a library when the standard library, `numpy`, `scipy`, `pandas` or `matplotlib` already does the job. Justify any new dependency in `docs/ARCHITECTURE.md`.

## Engineering standards (permanent)

**Core principle.** Never trade code quality for short-term speed. Every change must fit the existing architecture and be understandable to an experienced developer who has never seen the project.

**Structure.** Group code by responsibility. Before creating a file, inspect the existing layout and decide where it belongs. Never create two files with overlapping responsibilities, and never add folders or nesting that do not earn their place.

**Single responsibility.** Each module and function has one clear job. Split a file when it handles several unrelated concerns, but do not split for its own sake. No circular imports.

**Consistency.** Follow the conventions above. Change a convention only for a clear reason, and update this file when you do.

**No duplication.** Search for an existing implementation before writing one. There is one authoritative implementation of each model rule (for example, the battery energy balance lives only in the optimiser).

**Code quality.** Readable, modular, typed, free of dead code, unused imports, debugging prints, commented-out old code and hardcoded configuration.

**Before implementing a feature:**
1. Understand the request.
2. Read the affected code and `docs/ARCHITECTURE.md`.
3. Reuse what exists; decide where new code belongs.
4. Consider the architectural consequences.
5. Implement using existing conventions.
6. Add or update tests and run them.
7. Update documentation.

**Testing.** Test important model logic, edge cases and error handling. For the optimiser, test physical feasibility (state of charge within bounds, power limits, energy balance) as well as profit. Never claim something works without running it.

**Documentation.** Keep `README.md`, `docs/ARCHITECTURE.md` and this file accurate. Out-of-date instructions are a bug.

**Technical debt.** Record issues worth fixing but not urgent in `TECHNICAL_DEBT.md`. Do not do large unrelated refactors inside a feature change.

**Periodic review.** At each stage milestone in `docs/PLAN.md` (or every 5 to 10 significant changes), review the whole repository: oversized files, duplication, module boundaries, unused dependencies, test coverage and documentation accuracy. Propose fixes.

**Large refactors need approval.** Before any substantial restructuring, explain the change, its benefits and its risks, and wait for Alex's agreement.

## Strict rules

1. Never create a file without knowing why it exists and where it belongs.
2. Never duplicate existing functionality.
3. Never introduce an architectural pattern without justification.
4. Never let one module become responsible for the whole application.
5. Never leave temporary development code behind.
6. Never silently break existing behaviour; run the tests.
7. Never leave documentation significantly out of date.
8. Never refactor at scale without understanding and explaining the consequences.
9. Never ignore the conventions in this file.
10. Never prioritise getting something working over keeping the structure sustainable.

## After every task

Check: is the code in the right place, consistent, free of duplication, with clean imports? Do the tests pass? Do docs need updating? Were unnecessary files created?

Then give a short summary: files created, files modified, architectural decisions, tests run, and any technical debt added to `TECHNICAL_DEBT.md`.
