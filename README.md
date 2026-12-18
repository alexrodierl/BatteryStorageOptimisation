# When does grid-scale battery storage pay?

**Question:** under what market conditions does a grid-scale battery earn enough from day-ahead electricity price arbitrage, alone or stacked with frequency response, to justify its capital cost?

This project schedules a 50 MW / 100 MWh battery against every half-hour of real 2025 GB prices (and every quarter-hour of Spanish prices) with a linear programme, forecasts prices the way a real operator must, puts the revenue through a 15-year investment model, and finds the break-even conditions.

## Headline results (2025)

| | Result |
|---|---|
| LP profit with perfect foresight, GB | **1.86m GBP**, 34 % more than a rule-of-thumb baseline |
| Profit when planning on a regression forecast | **1.12m GBP**: 60 % kept; perfect information worth **0.74m GBP a year** |
| Monte Carlo, 1,000 simulated years | mean 1.06m, 5th–95th percentile 0.92m–1.22m GBP |
| GB investment case (400 GBP/kW, 15 years, 8 % real) | NPV **−10.4m GBP**, IRR −2.3 %, P(NPV > 0) = **0 %** |
| Break-even capex at 2025 GB spreads | **220 GBP/kW** (forecasting), 331 GBP/kW (perfect foresight) |
| Break-even average daily spread at 400 GBP/kW | **112 GBP/MWh** (forecasting), 85 GBP/MWh (perfect foresight); GB 2025 was 73 |
| Spain, same battery, perfect foresight | spread 85 GBP/MWh, NPV **+2.3m GBP**, IRR 9.9 % |
| Spain, planning on its own regression forecast | 88 % of perfect profit kept; NPV **−0.1m GBP**, IRR 7.9 % (break-even) |
| GB, Dynamic Containment alone (lower bound) | 2.81m GBP a year; NPV **−0.4m GBP**, IRR 7.7 % |
| GB, DC stacked on forecast arbitrage (provisional\*) | 3.20m GBP a year; NPV **+2.7m GBP**, IRR 10.2 %; break-even capex 447 GBP/kW |
| Same, DC prices −25 % / −50 % | NPV −1.1m / −4.6m GBP |

\* Without the state-of-charge headroom constraint, which is still to be written (`reserve_headroom`, a TODO): an upper bound for perfect foresight.

**Answer:** arbitrage alone pays when the average gap between a day's highest and lowest price is above about 85 GBP/MWh for a perfectly informed operator, or about 110 GBP/MWh for one that forecasts, at today's capex. With a realistic forecast Spain sits at break-even and GB far below. Stacking Dynamic Containment makes a GB battery roughly break-even to modestly profitable at 2025 DC prices, but a 25 % fall in those prices, smaller than their swings since 2023, turns it negative. At 400 GBP/kW a 2-hour battery is not a robust merchant investment in either market.

![Break-even capex against price spread](results/break_even_2025.png)

The full write-up, with method, charts and limitations, is in **[docs/REPORT.md](docs/REPORT.md)**.

## Method in brief

1. **Optimise.** For each day, a linear programme (SciPy HiGHS) chooses charge and discharge power to maximise revenue minus a wear charge, subject to the energy balance, power limits, capacity limits and a 90 % round-trip efficiency.
2. **Forecast.** Tomorrow's prices are forecast using only data available today: a naive same-time-last-week forecast, and a least-squares regression on lagged prices, time of day and day of week (MAE 18.95 against 26.39 GBP/MWh on unseen 2025 data).
3. **Settle.** The LP plans on the forecast and is paid the real prices; the gap to perfect foresight is the value of perfect information.
4. **Simulate.** A block bootstrap of forecast errors gives 1,000 price years and a revenue distribution.
5. **Value.** NPV, IRR, payback and LCOS with capacity fade and augmentation; every assumption is sourced or marked as a guess in [config/assumptions.toml](config/assumptions.toml).
6. **Stress.** A tornado chart and exact break-evens for capex and price spread; the backtest is repeated on Spanish OMIE prices, with perfect foresight and with a Spanish forecast.
7. **Stack.** Each half-hour the LP splits power between arbitrage and reserved Dynamic Containment availability (NESO clearing prices), keeping energy and room to deliver it; NPV is recomputed with DC prices at 100, 75 and 50 %.

![Tornado chart](results/tornado_2025.png)

## Run it

Python 3.11 or later; the pinned versions in `requirements.txt` are tested on Python 3.13.

```bash
pip install -r requirements.txt
python -m pytest                             # run the tests
python src/rebuild.py                        # rebuild every result and chart from scratch (about 1 minute)
streamlit run app/dashboard.py               # interactive dashboard
```

The rebuild empties `results/` and reproduces the committed files exactly (checked in a fresh virtual environment). Each step can also be run on its own:

```bash
python src/battery_lp.py --date 2025-06-21   # schedule one real GB day
python src/backtest.py                       # every 2025 day, LP against the baseline
python src/forecast.py                       # forecast errors (MAE, RMSE)
python src/uncertainty.py                    # forecast-then-optimise and Monte Carlo
python src/finance.py                        # NPV, IRR, payback, LCOS, P(NPV > 0)
python src/sensitivity.py                    # tornado chart and break-evens
python src/markets.py                        # GB against Spain
python src/stacking.py                       # arbitrage plus Dynamic Containment
python src/rebuild.py                        # every result and chart, in order
```

### Dashboard

`streamlit run app/dashboard.py` opens a page in the browser (http://localhost:8501). Sliders set power, capacity, round-trip efficiency, the LP's wear charge and energy capex; the page reruns a full year of forecast-then-optimise trading for that design (about 2 seconds, then cached) and shows net revenue, capex, NPV, IRR and payback. Pick a date to see that day's prices, schedule and state of charge. The Monte Carlo histogram, NPV distribution, tornado and break-even charts are shown from `results/`.

![Dashboard](docs/dashboard.png)

### Other options

`python src/battery_lp.py` runs a built-in sample day, `python src/battery_lp.py prices.csv` runs a file with one price per line, `--sample-days` charts five chosen days, and `python src/price_summary.py` prints price statistics.

Prices come from the Elexon Insights API (GB, Market Index Data, no key), OMIE day-ahead files (Spain) and the NESO data portal (Dynamic Containment clearing prices, no key). All are cached in `data/`, so the scripts run offline after the first download. Charts and tables are written to `results/`.

## Repository

| Path | Contents |
|---|---|
| `src/` | model code, one module per job: see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| `config/assumptions.toml` | investment assumptions with units, sources and status |
| `app/dashboard.py` | Streamlit dashboard |
| `tests/` | pytest suite: physical feasibility, finance identities, no look-ahead in forecasts; run by GitHub Actions on every pull request |
| `docs/` | [research report](docs/REPORT.md), [plan](docs/PLAN.md), [architecture](docs/ARCHITECTURE.md) |
| `results/` | charts and CSV outputs |
| [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md) | known simplifications and planned fixes |

## Main limitations

Stacked results omit the state-of-charge headroom until it is written; DC delivery energy is not modelled; the Balancing Mechanism and Spain's balancing services are excluded; one year of prices; five finance inputs are guesses; the battery is assumed not to move prices. Details in the [report](docs/REPORT.md#5-limitations).
