# Battery Storage Optimisation

**Question:** under what market conditions does a grid-scale battery earn enough from electricity price arbitrage to justify its capital cost?

The model decides when a battery should charge and discharge against day-ahead prices in Great Britain and Spain, using linear programming, then evaluates the investment (NPV, IRR) under price uncertainty.

## Status
- [x] Stage 4 starter: LP schedule for one day of sample prices (`src/battery_lp.py`)
- [x] Rule-based baseline to compare against (`naive_schedule`, printed beside the LP result)
- [x] Real GB half-hourly prices from Elexon (`src/data.py`, cached in `data/prices_gb.csv`)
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
python src/price_summary.py                  # 2025 price statistics
python -m pytest                             # run the tests
```

The first real-data run downloads 2025 from the Elexon Insights API (Market Index Data, no key) and saves it to `data/prices_gb.csv`; later runs read that file.

![Sample schedule](results/schedule_sample.png)
