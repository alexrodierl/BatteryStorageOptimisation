# Battery Storage Optimisation

**Question:** under what market conditions does a grid-scale battery earn enough from electricity price arbitrage to justify its capital cost?

The model decides when a battery should charge and discharge against day-ahead prices in Great Britain and Spain, using linear programming, then evaluates the investment (NPV, IRR) under price uncertainty.

## Status
- [x] Stage 4 starter: LP schedule for one day of sample prices (`src/battery_lp.py`)
- [x] Rule-based baseline to compare against (`naive_schedule`, printed beside the LP result)
- [x] Real GB half-hourly prices from Elexon (`src/data.py`, cached in `data/prices_gb.csv`)
- [x] Degradation cost per MWh discharged, and a full-capacity baseline that pays it too
- [x] Year backtest for 2025, charge carried between days (`src/backtest.py`)
- [x] Value of charge left at midnight tested (`stored_energy_value`, `end_of_day_comparison`)
- [x] Price forecasts and the value of perfect information (`src/forecast.py`, `src/uncertainty.py`)
- [x] Monte Carlo distribution of annual profit (`src/uncertainty.py`)
- [x] Investment case: NPV, IRR, payback, LCOS and P(NPV > 0) (`src/finance.py`, `config/assumptions.toml`)
- [ ] Spanish prices (OMIE)
- [ ] Sensitivity analysis

Full plan: [docs/PLAN.md](docs/PLAN.md). Code structure: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run
```bash
pip install -r requirements.txt
python src/battery_lp.py                     # built-in sample day
python src/battery_lp.py prices.csv          # one price per line
python src/battery_lp.py --date 2025-06-21   # one real GB day
python src/battery_lp.py --sample-days       # five chosen 2025 days, charts in results/
python src/backtest.py                       # every 2025 day, LP against the baseline
python src/forecast.py                       # fit forecasts on 2024, MAE on 2025
python src/uncertainty.py                    # forecast-then-optimise and Monte Carlo, 2025
python src/finance.py                        # NPV, IRR, payback, LCOS, P(NPV > 0)
python src/price_summary.py                  # 2025 price statistics
python -m pytest                             # run the tests
```

The first real-data run downloads 2024 and 2025 from the Elexon Insights API (Market Index Data, no key) and saves it to `data/prices_gb.csv`; later runs read that file.

![Sample schedule](results/schedule_sample.png)

## Results: GB 2025 backtest

A 50 MW / 100 MWh battery, 90 % round trip, trading every GB day of 2025 against Market Index prices. Each day is optimised knowing only that day's prices; charge left at midnight is carried into the next day. Degradation is charged at 10 GBP per MWh discharged (an assumption, swept below). Two days with missing prices (28 and 29 June) are skipped.

| | Annual profit (GBP) | Equivalent full cycles |
|---|---:|---:|
| LP | 1,856,510 | 540 |
| Naive rule | 1,387,910 | 320 |
| **LP uplift** | **+33.8 %** | |

| Degradation cost (GBP/MWh) | LP | Naive | Uplift | LP periods charging and discharging at once | Days one cycle pays |
|---:|---:|---:|---:|---:|---:|
| 0 | 2,446,027 | 1,694,169 | 44.4 % | 176 | 365 |
| 5 | 2,128,522 | 1,540,598 | 38.2 % | 5 | 365 |
| 10 | 1,856,510 | 1,387,910 | 33.8 % | 0 | 364 |
| 20 | 1,404,456 | 1,092,204 | 28.6 % | 0 | 355 |

The LP is an upper bound: it has perfect foresight within each day. Its advantage narrows as wear gets dearer, because the cost removes the shallow extra cycles that only the LP finds. Daily results are in [results/backtest_2025.csv](results/backtest_2025.csv).

![Monthly profit](results/backtest_2025_monthly.png)
![Profit against degradation cost](results/backtest_2025_degradation.png)

### Value of charge left at midnight

Each backtest day ends with its end of day free. Charge left at midnight can be given a value: the shadow price of charge at the start of the next day (the dual value of the LP's first energy-balance row, about the next day's cheapest useful price divided by charging efficiency, not its mean price). The value must be known when the day is planned, so it comes from a two-day-ahead forecast.

| Value of charge at midnight | Mean value (GBP/MWh) | LP annual profit | Uplift over naive rule |
|---|---:|---:|---:|
| None (used in all other results) | | 1,856,510 | 33.8 % |
| Mean price of a two-day-ahead forecast x ETA_D, less wear | 60.6 | 1,805,735 | 30.1 % |
| Shadow price of a two-day-ahead forecast | 60.3 | 1,809,251 | 30.4 % |
| Shadow price of the real next-day prices (bound, not tradable) | 67.9 | 1,878,544 | 35.4 % |

Even knowing the next day exactly adds only 22,000 GBP (1.2 %). The forecast value correlates weakly with the true one (0.39), and its errors cost more than its successes earn, so it lowers profit; scaling it down does not help, and 2024 shows the same pattern. The naive rule's 82 winning days are charge it carried into the next morning: the profit moves between days but is not lost by the LP over the year.

## Results: forecasts and the value of perfect information (GB 2025)

A schedule for day D uses only prices up to the end of D-1. Two tests, both on data the model never saw:

| Forecast of tomorrow's half-hourly prices | Fit Jan-Sep 2025, test Oct-Dec 2025: MAE | RMSE | Fit 2024, test all 2025: MAE | RMSE |
|---|---:|---:|---:|---:|
| Naive: same time last week | 22.12 | 32.03 | 26.39 | 48.46 |
| Regression on yesterday, last week, yesterday's mean, time of day, day of week | 16.35 | 22.50 | 18.95 | 35.35 |

(GBP/MWh.) RMSE squares each miss before averaging, so it weighs price spikes more heavily; the regression cuts both by about a quarter. The 2024 fit is the one used below, because a forecast for every day of 2025 cannot come from a model fitted on part of 2025.

The LP then plans each day on a forecast, the schedule is carried out, and it is paid the real prices:

| LP planned on | Annual profit (GBP) | Share of perfect foresight | Gap: value of perfect information |
|---|---:|---:|---:|
| Real prices (perfect foresight) | 1,856,510 | 100 % | 0 |
| Regression forecast | 1,116,459 | 60.1 % | 740,051 |
| Naive forecast | 921,135 | 49.6 % | 935,375 |

The forecast runs idle on two more days (5 and 6 July, whose lags fall on the missing 28 and 29 June); those days earn 10,923 GBP under perfect foresight, so the like-for-like gap for the regression is about 729,000 GBP. A battery that must commit a schedule before prices are known keeps about 60 % of the perfect-foresight profit; the result applies to that case, not to a price-taking bid placed in the day-ahead auction.

### Monte Carlo: 1,000 simulated price years

A simulated year is the regression forecast plus 2025 forecast errors resampled in whole weeks (a block bootstrap). The schedule is fixed from the forecast, so only the prices it is paid change.

| Annual profit, LP on regression forecast | GBP |
|---|---:|
| Mean | 1,060,037 |
| 5th percentile | 917,475 |
| 95th percentile | 1,223,287 |
| Actual 2025 | 1,116,459 (74th percentile) |

The actual year sits above the mean because the real errors favoured the schedule: in the periods the battery discharged, real prices beat the forecast by 5.50 GBP/MWh on average, against 0.91 in the periods it charged (2.28 over all periods). The regression under-forecasts the peaks the battery sells into. Resampling errors in weeks breaks that link between the error and the schedule. The spread holds 2025's price level fixed and only reshuffles errors, so it understates the risk from a change in gas prices or volatility; that belongs in the Stage 7 sensitivity analysis.

![Forecasts against actual prices](results/forecast_2025_week.png)
![Monte Carlo histogram](results/uncertainty_2025_histogram.png)

## Results: investment case (GB 2025 revenue)

Assumptions are in [config/assumptions.toml](config/assumptions.toml), each with its unit, source and a status of sourced, derived or **guess**. Base case: capex 140 GBP/kWh plus 120 GBP/kW (20.0m GBP for 50 MW / 100 MWh, 400 GBP/kW), fixed O&M 1.5 % of capex a year, capacity fade 2 % a year restored in year 8 at 60 % of today's cell price, 15-year life, 8 % real discount rate.

Revenue is the 2025 net trading revenue (sales minus purchases) of the LP planned on the regression forecast. The LP's 10 GBP/MWh wear charge is left out here, because the finance model counts wear directly as capacity fade and augmentation.

| Revenue from | Net revenue a year | NPV | IRR | Payback | LCOS (GBP/MWh) | Average sale price |
|---|---:|---:|---:|---:|---:|---:|
| LP on regression forecast | 1,579,017 | -10,396,004 | -2.3 % | never | 130.4 | 102.6 |
| LP with perfect foresight (bound) | 2,369,244 | -4,005,027 | 4.5 % | 10.8 years | 118.5 | 108.9 |

LCOS is the price every MWh discharged would have to fetch to repay capex, running costs and the energy bought, in present-value terms. It is above the average sale price in both cases, so the investment does not pay.

**Probability that NPV > 0: 0 %.** Each of 10,000 revenue paths draws its yearly revenue from the 1,000 Stage 5 simulated years: either independently each year (NPV P5 to P95: -11.19m to -10.50m) or one draw kept for the whole life (-12.01m to -9.54m). No path comes close to zero.

This answers a narrow question: **day-ahead arbitrage alone does not justify a GB battery at 2025 prices.** GB batteries also earn from the Balancing Mechanism and frequency services. Cornwall Insight puts total 2-hour revenues at about 96 GBP/kW in 2025 ([energy-storage.news](https://www.energy-storage.news/uk-battery-storage-revenues-forecast-to-rebound-after-challenging-period-cornwall-insight-says)); the arbitrage here is 32 GBP/kW.

![NPV distribution](results/npv_2025_histogram.png)
