# When does grid-scale battery storage pay?

**Question:** under what market conditions does a grid-scale battery earn enough from day-ahead electricity price arbitrage, alone or stacked with frequency response, to justify its capital cost?

This project schedules a 50 MW / 100 MWh battery against every half-hour of real GB prices in 2024 and 2025 (and every quarter-hour of Spanish prices in 2025) with a linear programme, alone or stacked with Dynamic Containment frequency response, forecasts prices the way a real operator must, puts the revenue through a 15-year investment model with sourced costs, and finds the break-even conditions.

## Headline results

Capex 390 GBP/kW, 15-year life, 8.9 % real hurdle rate (CEPA for DESNZ). "Forecast" plans each day on a regression forecast fitted on the year before and is paid the real prices.

| GB | 2025 NPV (IRR) | 2024 NPV (IRR) | Break-even capex, 2025 | Break-even daily spread, 2025 |
|---|---:|---:|---:|---:|
| Arbitrage only, forecast | **−11.7m GBP** (−4.1 %) | −12.7m (−5.6 %) | 191 GBP/kW | 120 GBP/MWh |
| Arbitrage only, perfect foresight | −5.6m (3.4 %) | −7.6m (1.2 %) | 295 GBP/kW | 91 GBP/MWh |
| Arbitrage + DC, forecast | **−1.1m GBP** (7.9 %) | −6.5m (2.5 %) | 371 GBP/kW | 81 GBP/MWh |
| Arbitrage + DC, perfect foresight | +4.5m (12.8 %) | −2.0m (7.0 %) | 467 GBP/kW | 51 GBP/MWh |

GB's average daily spread (highest minus lowest price) was 73 GBP/MWh in 2025 and 66 in 2024.

| | Result |
|---|---|
| LP against a rule-of-thumb baseline, GB 2025 | 1.74m GBP after wear, **32 %** more |
| Planning on a forecast, GB / Spain | keeps **57 %** / **88 %** of perfect-foresight profit; perfect information worth 0.75m GBP a year in GB |
| Spain 2025, arbitrage only | spread 86 GBP/MWh; NPV **+0.45m** (9.3 %) with perfect foresight, **−1.9m** (7.1 %) on a forecast |
| P(NPV > 0), arbitrage only | **0 %** over forecast errors and over 2024 to 2025 price levels |
| P(NPV > 0), stacked, forecast | **0 %** with independent years; **21.5 %** if one 2024 to 2025 price level holds for life |
| DC prices −25 % / −50 % (stacked, forecast) | NPV −4.6m / −8.1m GBP |
| State-of-charge headroom for DC | costs 0.48m GBP a year (perfect foresight) |

**Answer:** a 2-hour battery at 390 GBP/kW does not pay on day-ahead arbitrage in GB or Spain, in 2024 or 2025. Arbitrage needs an average daily spread of about 120 GBP/MWh for a forecasting operator (90 with perfect foresight), the same in both years. Stacking Dynamic Containment brings a GB battery close at 2025 DC prices, but not at 2024's, which were 35 % lower. Of the inputs that are still guesses (fixed O&M, round-trip efficiency, design size), none changes the answer when moved by ±25 %, except that a shorter 1.5-hour design turns the stacked forecasting case positive (+2.0m GBP).

![Break-even capex against price spread](results/break_even_2025.png)

The full write-up, with method, charts and limitations, is in **[docs/REPORT.md](docs/REPORT.md)**.

## Method in brief

1. **Optimise.** For each day, a linear programme (SciPy HiGHS) chooses charge and discharge power to maximise revenue minus a wear charge derived from LFP cycle life, subject to the energy balance, power limits, capacity limits and a 90 % round-trip efficiency. A day where the LP would charge and discharge at once is re-solved as a mixed-integer programme.
2. **Forecast.** Tomorrow's prices are forecast using only data available today: a naive same-time-last-week forecast, and a least-squares regression on lagged prices, time of day and day of week (MAE 18.95 against 26.39 GBP/MWh on unseen 2025 data). A monthly rolling refit was tested and rejected.
3. **Settle.** The LP plans on the forecast and is paid the real prices; the gap to perfect foresight is the value of perfect information.
4. **Simulate.** A block bootstrap of forecast errors, and whole years of 2024 to 2025 price levels, give revenue distributions and P(NPV > 0).
5. **Value.** NPV, IRR, payback and LCOS with capacity fade and augmentation; every assumption is sourced, derived or marked as a guess in [config/assumptions.toml](config/assumptions.toml).
6. **Stress.** A tornado chart, exact break-evens for capex and price spread, each remaining guess moved by ±25 %, Spain against GB, and 2024 against 2025.
7. **Stack.** On EFA days, the LP splits power between arbitrage and Dynamic Containment availability (NESO clearing prices), keeping enough energy and free room to deliver the reserve for 15 minutes; NPV is recomputed with DC prices at 100, 75 and 50 %.

![Tornado chart](results/tornado_2025.png)

## Run it

Python 3.11 or later; the pinned versions in `requirements.txt` are tested on Python 3.13.

```bash
pip install -r requirements.txt
python -m pytest                             # run the tests
python src/rebuild.py                        # rebuild every result and chart from scratch (about 4 minutes)
streamlit run app/dashboard.py               # interactive dashboard
```

The rebuild empties `results/` and reproduces the committed files exactly (checked in a fresh virtual environment). Each step can also be run on its own:

```bash
python src/battery_lp.py --date 2025-06-21   # schedule one real GB day
python src/backtest.py                       # every 2025 day, LP against the baseline
python src/backtest.py 2024                  # the same for 2024
python src/forecast.py                       # forecast errors (MAE, RMSE)
python src/uncertainty.py                    # forecast-then-optimise and Monte Carlo
python src/finance.py                        # NPV, IRR, payback, LCOS, P(NPV > 0)
python src/sensitivity.py                    # tornado chart and break-evens
python src/markets.py                        # GB against Spain
python src/stacking.py                       # arbitrage plus Dynamic Containment
python src/robustness.py                     # 2024 against 2025; NPV at 2024 to 2025 price levels
python src/rebuild.py                        # every result and chart, in order
```

### Dashboard

`streamlit run app/dashboard.py` opens a page in the browser (http://localhost:8501). Sliders set power, capacity, round-trip efficiency, the LP's wear charge and energy capex; radio buttons choose arbitrage only or arbitrage plus Dynamic Containment, and perfect foresight or the forecast. The page reruns a full year of trading for that design (a few seconds, then cached) and shows net revenue (split into arbitrage and DC), capex, NPV, IRR and payback. Pick a date to see that day's prices, schedule and state of charge; in the stacked case it also shows the reserve held and the band the state of charge must stay within to deliver it. The Monte Carlo, NPV, tornado, break-even, stacking and price-level charts are shown from `results/`.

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

DC delivery energy is not modelled; the Balancing Mechanism and Spain's balancing services are excluded; two similar years of prices; fixed O&M, round-trip efficiency and the design size are still guesses; the battery is assumed not to move prices. Details in the [report](docs/REPORT.md#5-limitations).
