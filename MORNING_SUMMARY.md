# Morning summary

Overnight work on Stages 5 to 8 of `docs/PLAN.md`. Each stage is a draft pull request based on the one before, so they read and merge in order. Nothing has been merged.

| PR | Branch | Based on |
|---|---|---|
| [#6 Stage 5: forecasting and uncertainty](https://github.com/alexrodierl/BatteryStorageOptimisation/pull/6) | `claude/festive-lamport-kdpqyj` | `main` |
| [#7 Stage 6: investment case](https://github.com/alexrodierl/BatteryStorageOptimisation/pull/7) | `claude/stage-6-investment-case` | Stage 5 |
| [#8 Stage 7: sensitivity, Spain, report](https://github.com/alexrodierl/BatteryStorageOptimisation/pull/8) | `claude/stage-7-sensitivity` | Stage 6 |
| [#9 Stage 8: dashboard, config, CI](https://github.com/alexrodierl/BatteryStorageOptimisation/pull/9) | `claude/stage-8-dashboard` | Stage 7 |

## Stage 5: forecasting and uncertainty (#6)

**What it does.** Tests a value for charge left at midnight; adds `src/forecast.py` (naive and regression forecasts, MAE and RMSE) and `src/uncertainty.py` (plan on a forecast, settle at real prices; Monte Carlo).

**Key numbers (GB 2025, 50 MW / 100 MWh).**

| | |
|---|---|
| LP, perfect foresight | 1,856,510 GBP (+33.8 % over the naive rule) |
| Midnight value from a forecast | 1,809,251 GBP (+30.4 %): **lower**, so the default stays at no value |
| Forecast MAE / RMSE, Jan–Sep fit, Oct–Dec test | naive 22.12 / 32.03; regression 16.35 / 22.50 GBP/MWh |
| LP planned on regression forecast | 1,116,459 GBP (60.1 % of perfect); value of perfect information 740,051 |
| LP planned on naive forecast | 921,135 GBP (49.6 %) |
| Monte Carlo, 1,000 years | mean 1,060,037; P5 917,475; P95 1,223,287 GBP |

**What didn't work.** Valuing midnight charge lowered profit, even with the better "shadow price" valuation. A perfectly known next day adds only 1.2 %, so a forecast's errors outweigh it. Recorded in the PR; the function is kept for testing.

## Stage 6: investment case (#7)

**What it does.** `src/finance.py` and `config/assumptions.toml`: capex, O&M, fade, augmentation, life, discount rate, each with a source and a status. Five are marked **guess**.

| Revenue from | NPV | IRR | Payback | LCOS vs average sale price |
|---|---:|---:|---:|---:|
| Regression forecast | −10.40m | −2.3 % | never | 130.4 vs 102.6 GBP/MWh |
| Perfect foresight | −4.01m | 4.5 % | 10.8 years | 118.5 vs 108.9 |

**P(NPV > 0) = 0 %** over 10,000 revenue paths drawn from the Monte Carlo years.

## Stage 7: sensitivity, Spain, report (#8)

**What it does.** A `Battery` dataclass threaded through every model; tornado chart; break-even capex and spread; Spanish OMIE prices; `docs/REPORT.md`; README rewritten as a front page.

| | Forecasting | Perfect foresight |
|---|---:|---:|
| Break-even capex at 2025 GB spreads | 220 GBP/kW | 331 GBP/kW |
| Break-even average daily spread at 400 GBP/kW | 111.6 GBP/MWh | 85.1 GBP/MWh |

GB 2025 average daily spread: 73.2 GBP/MWh. Biggest tornado bars: capex (±25 % moves NPV by 11.6m), duration (4 h is worst: −19.5m), volatility.

Spain 2025, perfect foresight: spread 85.3, LP profit 2.62m GBP, **NPV +2.27m, IRR 9.9 %**. Spain's spread sits on the GB break-even spread, a useful cross-check.

**What needed help.** OMIE was blocked by the session's network policy; `www.omie.es` was added to the environment's allowed hosts (approved). Two days (30 Oct and 27 Nov 2025) exist only as later file versions; the downloader now tries versions 1 to 5.

## Stage 8: dashboard, audit and polish (#9)

**What it changed.**
- `app/dashboard.py`: Streamlit dashboard. Sliders for power, capacity, efficiency, wear charge and energy capex re-run a year of trading for that design (about 2 s, then cached) and update revenue, capex, NPV, IRR and payback live. A date picker shows the day's prices, schedule and state of charge, and the Monte Carlo, NPV, tornado and break-even charts are on the page.
- One config: `src/config.py` reads `config/assumptions.toml`, which now also holds the reference battery and the LP's wear charge. No assumed number is left in code.
- `python src/rebuild.py` rebuilds all 16 results files in about a minute. On a fresh clone in a new virtual environment every file came back byte-identical.
- `requirements.txt` pinned; GitHub Actions runs the tests on every pull request.
- Audit: docstrings and type hints on every public function, small splits (`finance.returns`, `battery_lp.schedule_figure`), stale docs fixed. Three larger restructures are proposed in the PR with benefits and risks, and not done.
- Tests: 176 pass (164 at the end of Stage 7).

**How to launch the dashboard.**

```bash
pip install -r requirements.txt
streamlit run app/dashboard.py
```

It opens at http://localhost:8501. The base design should show NPV −£10.40m and IRR −2.3 %.

**Did not do.** The large refactors listed in PR #9 (splitting `battery_lp.py` into `optimiser.py` and `plotting.py`, making `src/` a package, separate dashboard requirements): each needs your agreement under CLAUDE.md.

## CV bullet points

**Engineering version**
- Built a Python linear-programming model (SciPy/HiGHS) that schedules a 50 MW / 100 MWh battery against every half-hour of 2025 GB and Spanish day-ahead prices, earning 34 % more than a rule-based strategy; 176 automated tests check physical feasibility, finance identities and forecast look-ahead, run in GitHub Actions CI.
- Developed a day-ahead price forecast (least-squares regression on lagged prices and calendar effects) that cut out-of-sample error by 28 % against a naive benchmark (MAE 18.95 vs 26.39 GBP/MWh), and showed that planning on it captures 60 % of perfect-foresight profit.
- Shipped an interactive Streamlit dashboard and a one-command pipeline that rebuilds every result byte-identically in a clean environment, with all assumptions held in one sourced configuration file.

**Finance version**
- Valued a 20m GBP grid-scale battery from 2025 market data: NPV −10.4m GBP and IRR −2.3 % on day-ahead arbitrage in GB, against +2.3m GBP and a 9.9 % IRR (perfect foresight) in Spain; 0 % probability of a positive NPV across 10,000 Monte Carlo revenue paths.
- Identified the conditions for profitability: break-even capex of 220 GBP/kW (vs 400 assumed) or an average daily price spread of about 112 GBP/MWh (vs 73 in GB), and quantified the value of perfect price information at 0.74m GBP a year.
- Built the investment model with capacity fade, augmentation, LCOS and a tornado sensitivity, showing capex, battery duration and price volatility drive NPV most; delivered as a research report and an interactive dashboard.

## Things to check first

1. The **five guessed finance inputs** in `config/assumptions.toml` (power capex, O&M, fade, augmentation, discount rate). Capex alone moves NPV by 5.8m per 25 %.
2. The **0.85 GBP/EUR** exchange rate for Spain (guess).
3. Whether you agree with keeping the midnight value at zero (Stage 5 PR explains why).

## Five interview questions with model answers

**1. "Why a linear programme and not a simple rule?"**
Every relationship in the problem is linear: revenue is price × energy, the energy balance is a sum, the limits are bounds. A linear programme then finds the provably best schedule in milliseconds, and its dual values give the marginal value of stored energy for free. On 2025 prices it earns 34 % more than a sensible rule that charges in the cheapest hours and sells in the dearest, because it finds shallow extra cycles and times the peaks. The one thing that is not linear, the ban on charging and discharging at once, never binds once there is a wear cost, which I checked: zero periods with both at a 10 GBP/MWh wear charge.

**2. "Your perfect-foresight profit is 1.86m. Why is that not the revenue an investor should use?"**
Because the operator must commit a schedule before prices are known. I forecast tomorrow's prices using only data available today, plan on the forecast and pay the real prices. A regression that cuts forecast error by over a quarter still keeps only 60 % of the perfect-foresight profit, 1.12m. The 0.74m gap is the value of perfect information: the most any better forecast could ever add. Using the perfect-foresight number would raise NPV from −10.4m to −4.0m, which is the difference between "clearly no" and "close".

**3. "How did you turn uncertainty into a probability that the investment pays?"**
In two layers. First, I resampled the 2025 forecast errors in whole weeks (a block bootstrap, which keeps the daily shape and persistence of errors) and re-priced the fixed schedule, giving 1,000 revenue years: 5th to 95th percentile 0.92m to 1.22m GBP. Then I drew 15-year revenue paths from those years, either independently each year or one draw for the whole life, and computed NPV for each. None of 10,000 paths was positive. The honest caveat is that this captures settlement risk around 2025's price level, not a change of regime such as gas prices or more batteries narrowing spreads, which the volatility sensitivity covers instead.

**4. "So under what conditions is storage profitable?"**
The single best summary is the average daily spread, the gap between each day's highest and lowest price. At 400 GBP/kW, arbitrage breaks even at about 85 GBP/MWh with perfect foresight and 112 GBP/MWh for an operator that forecasts; GB in 2025 averaged 73. Equivalently, capex would have to fall to 220–330 GBP/kW. Spain's 2025 spread, 85, gave a positive NPV with perfect foresight, which independently confirms the threshold. The drivers are solar and wind penetration, which widen spreads, against storage build-out, which narrows them.

**5. "What is the weakest part of your analysis?"**
Three things. It covers day-ahead arbitrage only, while GB batteries earn about two-thirds of revenue from balancing and frequency services, so the GB NPV is a lower bound. Five finance inputs are informed guesses, and capex alone moves NPV by 5.8m per 25 %. And it rests on one year of prices: the Monte Carlo reshuffles forecast errors but cannot show a year with a different gas price. I would fix the last by simulating price levels and spreads from several historical years, and the first by adding a balancing-market revenue stream.
