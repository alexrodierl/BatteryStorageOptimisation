# Battery Storage Optimisation

**Question:** under what market conditions does a grid-scale battery earn enough from electricity price arbitrage to justify its capital cost?

The model decides when a battery should charge and discharge against day-ahead prices in Great Britain and Spain, using linear programming, then evaluates the investment (NPV, IRR) under price uncertainty.

## Status
- [x] Stage 4 starter: LP schedule for one day of sample prices (`src/battery_lp.py`)
- [ ] Rule-based baseline to compare against
- [ ] Real historical prices (Elexon for GB, OMIE for Spain)
- [ ] Forecasting and Monte Carlo
- [ ] Financial analysis and sensitivity

Full plan: [docs/PLAN.md](docs/PLAN.md). Code structure: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run
```bash
pip install -r requirements.txt
python src/battery_lp.py              # built-in sample day
python src/battery_lp.py prices.csv   # one price per line
python -m pytest                      # run the tests
```

![Sample schedule](results/schedule_sample.png)
