# When does grid-scale battery arbitrage pay? Evidence from Great Britain and Spain, 2025

## Abstract

This study asks under what market conditions a grid-scale battery earns enough from day-ahead price arbitrage to justify its capital cost. A linear programme schedules a 50 MW / 100 MWh lithium-ion battery (90 % round trip) against every half-hour of GB 2025 and every quarter-hour of Spain 2025. With perfect foresight of each day's prices the battery earns 1.86m GBP after a wear charge in GB, 34 % more than a rule-of-thumb baseline. A realistic battery must plan on a forecast. A regression forecast fitted on 2024 keeps 60 % of that profit, so perfect information is worth about 0.74m GBP a year. At an assumed capex of 400 GBP/kW (20m GBP), a 15-year life and an 8 % real discount rate, GB arbitrage alone gives an NPV of -10.4m GBP; none of 10,000 Monte Carlo revenue paths is profitable. The investment breaks even at a capex of 220 GBP/kW, or at an average daily spread (highest minus lowest price) of about 112 GBP/MWh against 73 GBP/MWh in GB 2025. Spain's solar-driven price shape, with an average daily spread of 85 GBP/MWh, gives the same battery a positive NPV (+2.3m GBP, IRR 9.9 %) under perfect foresight. The conclusion: **arbitrage pays when the average daily spread is above roughly 85 GBP/MWh for a perfectly informed operator, or 110 GBP/MWh for one that forecasts, at today's capex; GB in 2025 was below both, Spain at the first.**

## 1. Question and scope

Batteries make money from price arbitrage by charging when electricity is cheap and discharging when it is dear. Each MWh cycled loses about 10 % of its energy and wears the cells, so a cycle pays only if the sale price, after losses, beats the purchase price. The research question is whether the price differences in a real market are large and frequent enough to repay the capital.

The scope is deliberately narrow: day-ahead arbitrage only. Real GB batteries also earn from the Balancing Mechanism and frequency services. Cornwall Insight puts total 2-hour revenues at about 96 GBP/kW in 2025, against 32 GBP/kW from the arbitrage modelled here. The results are therefore a lower bound on battery revenue and a direct answer about arbitrage.

## 2. Data

| Market | Source | Resolution | Period |
|---|---|---|---|
| GB | Elexon Insights API, Market Index Data (APXMIDP provider) | 30 minutes | 2024 and 2025 |
| Spain | OMIE day-ahead marginal price files (`marginalpdbc`) | hourly to 30 Sep 2025, 15 minutes after | 2025 |

GB timestamps are stored in UTC and days are cut in London time, so clock-change days have 46 or 50 periods. Gaps of up to two hours are interpolated; two GB days (28 and 29 June 2025) have longer gaps and are left idle. Spanish hourly prices are repeated four times onto a 15-minute grid, which is exact, and converted to GBP at an assumed 0.85 GBP/EUR.

## 3. Method

### 3.1 Scheduling: a linear programme

For each day with periods t of length Δt, the decision variables are charging power c_t, discharging power d_t and state of charge s_t. The LP maximises

  Σ_t ( p_t (d_t − c_t) − k d_t ) Δt

subject to the energy balance s_t = s_{t−1} + η_c c_t Δt − d_t Δt / η_d, power limits 0 ≤ c_t, d_t ≤ 50 MW and capacity limits 0 ≤ s_t ≤ 100 MWh. η_c = η_d = √0.9. The wear charge k = 10 GBP/MWh discharged stops the battery cycling for pennies; it is a dispatch penalty, not cash. Because every term is linear, the solver (HiGHS) returns the global optimum. The year is run day by day, with each day's closing charge carried into the next.

**Baseline.** A rule marks the n cheapest and n dearest periods of the day (n is enough to fill the battery), keeps the pairs where a cycle pays after losses and wear, and trades them in time order at full power.

**Value of charge at midnight.** The LP was also given a value for energy left at the end of the day: either the next day's forecast mean price × η_d, or the shadow price of charge (the dual value of the first energy-balance row, about the next day's cheapest useful price ÷ η_c). Both lowered 2025 profit, by 51,000 and 47,000 GBP. Even the real next day's shadow price, which no trader can know, adds only 22,000 GBP (1.2 %), so no value is used.

### 3.2 Forecasting

A schedule for day D is committed on D−1, so a forecast may use prices up to the end of D−1 only. Two forecasts:

* **Naive:** the price at the same time one week earlier.
* **Regression** (ordinary least squares): price = b₁ × (same time yesterday) + b₂ × (same time last week) + b₃ × (yesterday's mean) + 48 time-of-day effects + 6 weekday effects.

On a 25-hour day a 24-hour lag would land inside the unknown day. That lag falls back one more day, and a test changes every unknown price and checks that the forecast does not move.

### 3.3 Value of perfect information

The LP plans each day on a forecast; the schedule is carried out and paid the real prices. Perfect-foresight profit minus this profit is the value of perfect information: the most any better forecast could add.

### 3.4 Monte Carlo

A simulated year is the regression forecast plus 2025 forecast errors resampled in whole weeks (a block bootstrap, which keeps the shape of errors within a day and their persistence across days). The schedule was fixed before prices were known, so each simulated year only re-prices it.

### 3.5 Investment appraisal

Cash flows are in real GBP: capex in year 0 (140 GBP/kWh + 120 GBP/kW), then 15 years of net trading revenue (sales − purchases) less fixed O&M (1.5 % of capex). Capacity fades 2 % a year and is restored in year 8 at 60 % of today's cell cost; revenue scales with usable capacity. NPV is discounted at 8 % real; IRR solves NPV = 0; LCOS = (capex + PV of running and charging costs) ÷ PV of MWh discharged. Every assumption, its source and whether it is a guess is recorded in `config/assumptions.toml`; five are guesses.

### 3.6 Sensitivity and break-evens

A tornado moves six inputs one at a time. Price volatility is scaled about each day's mean, p′ = m_D + f (p − m_D), which keeps every day's average and multiplies every daily spread by f. NPV is linear in a common capex scale, so the break-even capex is solved exactly; the break-even spread solves NPV(f) = 0.

## 4. Results

### 4.1 Optimisation (GB 2025, perfect foresight)

| | Annual profit after wear (GBP) | Equivalent full cycles |
|---|---:|---:|
| LP | 1,856,510 | 540 |
| Naive rule | 1,387,910 | 320 |
| LP uplift | +33.8 % | |

| Wear charge (GBP/MWh) | LP | Naive | Uplift |
|---:|---:|---:|---:|
| 0 | 2,446,027 | 1,694,169 | 44.4 % |
| 5 | 2,128,522 | 1,540,598 | 38.2 % |
| 10 | 1,856,510 | 1,387,910 | 33.8 % |
| 20 | 1,404,456 | 1,092,204 | 28.6 % |

The LP's advantage comes from shallow extra cycles and from timing the evening peak; dearer wear removes the shallow cycles, so the uplift narrows.

| Value given to charge left at midnight | LP profit | Uplift |
|---|---:|---:|
| None (used throughout) | 1,856,510 | 33.8 % |
| Two-day-ahead forecast mean × η_d, less wear | 1,805,735 | 30.1 % |
| Shadow price of the two-day-ahead forecast | 1,809,251 | 30.4 % |
| Shadow price of the real next day (bound, not tradable) | 1,878,544 | 35.4 % |

The forecast value correlates only 0.39 with the true one; its errors cost more than its successes earn.

### 4.2 Forecasts

| Forecast | Fit Jan–Sep 2025, test Oct–Dec: MAE / RMSE | Fit 2024, test 2025: MAE / RMSE |
|---|---:|---:|
| Naive | 22.12 / 32.03 | 26.39 / 48.46 |
| Regression | 16.35 / 22.50 | 18.95 / 35.35 |

(GBP/MWh.) The regression cuts both errors by about a quarter. Fitted on 2024, most of its weight is on yesterday's mean level (0.42), then yesterday's same time (0.21), then last week (0.12).

![Forecasts against actual prices](../results/forecast_2025_week.png)

### 4.3 What forecasting costs

| LP plans on | Profit, paid real prices (GBP) | Share of perfect foresight |
|---|---:|---:|
| Real prices | 1,856,510 | 100 % |
| Regression forecast | 1,116,459 | 60.1 % |
| Naive forecast | 921,135 | 49.6 % |

The value of perfect information is about 0.74m GBP a year. A 28 % better forecast (MAE) raises captured profit by 10 percentage points; the battery's profit depends on getting the *timing* of the daily extremes right, which an average error measure only partly captures.

### 4.4 Revenue uncertainty

Over 1,000 simulated years the forecast strategy earns a mean of 1.06m GBP (5th percentile 0.92m, 95th 1.22m). The real 2025 outcome, 1.12m, sits at the 74th percentile: in the periods the battery sold, real prices beat the forecast by 5.50 GBP/MWh on average, against 0.91 where it bought, and resampling breaks that link.

![Monte Carlo histogram](../results/uncertainty_2025_histogram.png)

### 4.5 Investment case (GB)

| Revenue from | Net revenue a year | NPV | IRR | Payback | LCOS | Average sale price |
|---|---:|---:|---:|---:|---:|---:|
| Regression forecast | 1,579,017 | −10.40m | −2.3 % | never | 130.4 | 102.6 |
| Perfect foresight | 2,369,244 | −4.01m | 4.5 % | 10.8 years | 118.5 | 108.9 |

The LCOS, the break-even average sale price, is above what the battery achieves in both cases. Over 10,000 revenue paths drawn from the Monte Carlo years, P(NPV > 0) is 0 %, whether yearly draws are independent (NPV 5th to 95th percentile −11.2m to −10.5m) or one draw is held for the whole life (−12.0m to −9.5m).

### 4.6 Sensitivity

![Tornado chart](../results/tornado_2025.png)

| Input | Low → NPV | High → NPV |
|---|---|---|
| Capex | 75 % → −4.60m | 125 % → −16.19m |
| Duration | 1 h → −7.95m | 4 h → −19.51m |
| Price volatility | spreads ×0.75 → −15.19m | ×1.25 → −5.43m |
| Round-trip efficiency | 85 % → −12.79m | 95 % → −7.65m |
| Wear charge in the LP | 5 → −9.59m | 20 → −12.13m |
| Discount rate | 6 % → −9.15m | 10 % → −11.43m |

Capex, duration and volatility dominate. Duration cuts the "wrong" way for longer batteries: a 4-hour battery doubles the energy capex but finds few extra profitable hours in a day with one main peak, so a 1-hour battery loses least. No single change within these ranges turns NPV positive.

### 4.7 Break-evens: the answer to the research question

![Break-even capex against spread](../results/break_even_2025.png)

| Revenue from | Break-even capex at 2025 spreads | Break-even average daily spread at 400 GBP/kW |
|---|---:|---:|
| Regression forecast | 220 GBP/kW | 111.6 GBP/MWh (×1.52) |
| Perfect foresight | 331 GBP/kW | 85.1 GBP/MWh (×1.16) |

GB 2025's average daily spread was 73.2 GBP/MWh. Break-even capex rises almost linearly with spread: each extra 10 GBP/MWh of average spread is worth roughly 45 GBP/kW of capex for the forecasting battery and 60 GBP/kW for the perfectly informed one.

### 4.8 GB against Spain

![GB against Spain](../results/markets_2025.png)

| 2025, perfect foresight | GB | Spain |
|---|---:|---:|
| Mean price (GBP/MWh) | 79.9 | 55.5 |
| Average daily spread (GBP/MWh) | 73.2 | 85.3 |
| LP profit after wear (GBP) | 1,856,510 | 2,620,184 |
| LP uplift over naive rule | 33.8 % | 26.1 % |
| NPV | −4.01m | **+2.27m** |
| IRR | 4.5 % | 9.9 % |
| LCOS vs average sale price | 118.5 vs 108.9 | 88.6 vs 93.9 |

Spain's prices are lower on average but more spread within the day: solar drives the midday price to about 24 GBP/MWh on average and the evening peak follows. That regular "duck curve" earns a steadier monthly profit (the standard deviation of monthly profit is 22 % of its mean in Spain against 36 % in GB) and clears the investment hurdle under perfect foresight. Spain's spread (85.3) lies almost exactly at the break-even spread the GB sensitivity predicted (85.1), which supports the spread as the summary statistic. The naive rule does relatively better in Spain (smaller LP uplift), because a predictable shape is easy to trade.

## 5. Limitations

* **Arbitrage only.** Balancing Mechanism and frequency revenues are excluded, so GB NPVs are lower bounds.
* **Five finance inputs are guesses** (power capex, O&M, fade, augmentation, discount rate). A 25 % capex error alone moves NPV by about 5.8m GBP.
* **One year of prices.** 2025 is one draw. The Monte Carlo holds its price level fixed and the volatility scenario holds its daily shape fixed; a gas-price shock or new storage would change both.
* **Spain uses perfect foresight.** The forecast is fitted to GB half-hours. If Spain kept GB's 60 % capture its NPV would be negative; its regular solar shape probably forecasts better, but that is untested.
* **Price-taker.** The battery's own trades are assumed not to move prices. At 50 MW that is reasonable; for the fleet it is not.
* **Linear wear and the LP's wear charge** are simplifications; the wear charge is an assumed 10 GBP/MWh.
* **Exchange rate** for Spain is an assumed 0.85 GBP/EUR.

## 6. Conclusions

1. Optimisation matters: the LP earns 34 % more than a sensible rule on the same prices.
2. Information matters more: planning on a good forecast keeps only 60 % of the perfect-foresight profit. Perfect information is worth about 0.74m GBP a year to one 50 MW battery.
3. **On day-ahead arbitrage alone, a GB battery did not pay in 2025:** NPV −10.4m GBP for a forecasting operator, with no simulated path above zero.
4. **The condition for profitability is an average daily spread of about 85 GBP/MWh (perfect foresight) to 112 GBP/MWh (forecasting) at 400 GBP/kW**, or a capex of 220 to 330 GBP/kW at GB 2025 spreads. Spain in 2025 was at the first threshold; GB was below both.
5. Shorter batteries suffer least when spreads come from one daily peak; longer durations need multiple peaks or multi-day swings to pay for their energy capex.

The practical reading for an investor: a GB battery must stack other revenues, and its arbitrage value depends on spreads widening (more solar and wind, fewer gas peakers) faster than storage build-out narrows them.

## Reproducing

```bash
pip install -r requirements.txt
python src/backtest.py && python src/forecast.py && python src/uncertainty.py
python src/finance.py && python src/sensitivity.py && python src/markets.py
```

Code structure: [ARCHITECTURE.md](ARCHITECTURE.md). Known issues: [../TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md).
