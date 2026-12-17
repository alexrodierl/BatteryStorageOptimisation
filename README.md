# Battery Storage Optimisation

**Question:** under what market conditions does a grid-scale battery earn enough from electricity price arbitrage to justify its capital cost?

The model decides when a battery should charge and discharge against day-ahead prices in Great Britain and Spain, using linear programming, then evaluates the investment (NPV, IRR) under price uncertainty.

## Status
- [x] Stage 4 starter: LP schedule for one day of sample prices (`src/battery_lp.py`)
- [x] Rule-based baseline to compare against (`naive_schedule`, printed beside the LP result)
- [x] Real GB half-hourly prices from Elexon (`src/data.py`, cached in `data/prices_gb.csv`)
- [x] Degradation cost per MWh discharged, and a full-capacity baseline that pays it too
- [x] Year backtest for 2025, charge carried between days (`src/backtest.py`)
- [ ] Spanish prices (OMIE)
- [ ] Forecasting and Monte Carlo
- [ ] Financial analysis and sensitivity

Full plan: [docs/PLAN.md](docs/PLAN.md). Code structure: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run
```bash
pip install -r requirements.txt
python src/battery_lp.py                     # built-in sample day
python src/battery_lp.py prices.csv          # one price per line
python src/battery_lp.py --date 2025-06-21   # one real GB day
python src/battery_lp.py --sample-days       # five chosen 2025 days, charts in results/
python src/backtest.py                       # every 2025 day, LP against the baseline
python src/price_summary.py                  # 2025 price statistics
python -m pytest                             # run the tests
```

The first real-data run downloads 2025 from the Elexon Insights API (Market Index Data, no key) and saves it to `data/prices_gb.csv`; later runs read that file.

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
