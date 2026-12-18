# When does a grid-scale battery pay? Arbitrage and frequency response in Great Britain and Spain, 2025

## Abstract

This study asks under what market conditions a grid-scale battery earns enough from day-ahead price arbitrage to justify its capital cost. A linear programme schedules a 50 MW / 100 MWh lithium-ion battery (90 % round trip) against every half-hour of GB 2025 and every quarter-hour of Spain 2025. With perfect foresight of each day's prices the battery earns 1.86m GBP after a wear charge in GB, 34 % more than a rule-of-thumb baseline. A realistic battery must plan on a forecast. A regression forecast fitted on 2024 keeps 60 % of that profit, so perfect information is worth about 0.74m GBP a year. At an assumed capex of 400 GBP/kW (20m GBP), a 15-year life and an 8 % real discount rate, GB arbitrage alone gives an NPV of -10.4m GBP; none of 10,000 Monte Carlo revenue paths is profitable. The investment breaks even at a capex of 220 GBP/kW, or at an average daily spread (highest minus lowest price) of about 112 GBP/MWh against 73 GBP/MWh in GB 2025. Spain's solar-driven price shape, with an average daily spread of 85 GBP/MWh, gives the same battery a positive NPV (+2.3m GBP, IRR 9.9 %) under perfect foresight. The conclusion: **arbitrage pays when the average daily spread is above roughly 85 GBP/MWh for a perfectly informed operator, or 110 GBP/MWh for one that forecasts, at today's capex; GB in 2025 was below both, Spain at the first.**

Stage 9 adds GB Dynamic Containment (DC), a frequency-response service paid for availability, and lets the LP split power between the two every half-hour. Planning Spain on a forecast fitted to Spanish 2024 prices keeps 88 % of the perfect-foresight profit, against 60 % in GB, and puts Spain at break-even (NPV −0.1m GBP, IRR 7.9 % against an 8 % hurdle). In GB, DC at 2025 clearing prices lifts the forecasting battery from NPV −10.4m to −0.4m GBP holding DC alone and +0.1m GBP stacking DC with arbitrage (IRR 8.1 %, break-even capex 402 GBP/kW). Stacking adds little over DC alone once the battery must keep the charge to deliver its reserve. The gain rests on DC prices: 25 % lower and the forecasting battery loses 3.7m GBP, and 2025's DC Low price was roughly double its level of late 2023 to mid 2024. **A 2-hour GB battery at 400 GBP/kW is, at best, at break-even: investable only if DC prices hold near their 2025 level, and robust to a 25 % fall in them only at a capex below about 335 GBP/kW.**

## 1. Question and scope

Batteries make money from price arbitrage by charging when electricity is cheap and discharging when it is dear. Each MWh cycled loses about 10 % of its energy and wears the cells, so a cycle pays only if the sale price, after losses, beats the purchase price. The research question is whether the price differences in a real market are large and frequent enough to repay the capital.

Stages 4 to 8 model day-ahead arbitrage only. Real GB batteries also earn from the Balancing Mechanism and frequency services. Cornwall Insight puts total 2-hour revenues at about 96 GBP/kW in 2025, against 32 GBP/kW from the arbitrage modelled here. Stage 9 (sections 3.7, 4.9 and 4.10) adds the largest frequency service, Dynamic Containment, and a realistic forecast for Spain. The Balancing Mechanism and capacity market remain outside the model.

## 2. Data

| Market | Source | Resolution | Period |
|---|---|---|---|
| GB | Elexon Insights API, Market Index Data (APXMIDP provider) | 30 minutes | 2024 and 2025 |
| Spain | OMIE day-ahead marginal price files (`marginalpdbc`) | hourly to 30 Sep 2025, 15 minutes after | 2024 (to fit the forecast) and 2025 |
| GB Dynamic Containment | NESO data portal, EAC auction results (Results Summary), DC Low and DC High clearing prices | 4-hour EFA blocks | 2025 |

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

### 3.6 Sensitivity and break-evens (Stage 7)

A tornado moves six inputs one at a time. Price volatility is scaled about each day's mean, p′ = m_D + f (p − m_D), which keeps every day's average and multiplies every daily spread by f. NPV is linear in a common capex scale, so the break-even capex is solved exactly; the break-even spread solves NPV(f) = 0.

### 3.7 Revenue stacking: arbitrage plus Dynamic Containment

DC pays a battery for standing ready to respond to frequency deviations within a second. NESO buys it day-ahead in 4-hour EFA blocks, as two products: **DC Low** (discharge when frequency falls) and **DC High** (charge when it rises). The clearing price π is in GBP per MW of availability per hour. In 2025 DC Low averaged 3.92 and DC High 2.50 GBP/MW/h, so 50 MW held in both all year would earn 2.81m GBP: more than perfect-foresight arbitrage.

The LP gains two variables per period, reserved power r^L_t and r^H_t, and maximises

  Σ_t ( p_t (d_t − c_t) − k d_t + π^L_t r^L_t + π^H_t r^H_t ) Δt

subject to the arbitrage constraints and:

* **Power.** A full DC Low call adds r^L_t to whatever the battery is already discharging: d_t + r^L_t ≤ P. Likewise c_t + r^H_t ≤ P. (Conservative: a battery that is charging could also respond by stopping.)
* **Blocks.** r_t is constant within an EFA block.
* **State-of-charge headroom.** The battery must be able to deliver its reserve for τ hours (τ = 0.25, a guess pending the NESO service terms). Delivering r^L for τ hours takes r^L τ / η_d MWh out of the store, so that much must be in it. Absorbing r^H for τ hours puts η_c r^H τ MWh in, so that much room must be free:

  r^L_t τ / η_d ≤ s,     s + η_c r^H_t τ ≤ E,     for s = s_{t−1} and s = s_t.

  The charge moves in a straight line within a period, so its lowest and highest points are the period's ends; checking both ends covers every moment. At t = 0, s_{−1} is the known starting charge and moves to the right-hand side. All four rows are linear, so the problem stays an LP.

Availability is paid for readiness; the small amount of energy actually delivered when frequency moves is not modelled. The forecasting strategy plans on the regression forecast of power prices and on yesterday's DC price for the same half-hour (persistence), and is paid the real prices of both.

**What the headroom rows cost.** Without them, reserve competes for power only, and the stacked LP overstates the case: the forecasting battery's NPV fell from +2.7m to +0.1m GBP when they were added, and perfect foresight's from +10.8m to +7.2m. A useful benchmark that needs no optimisation is DC alone: full power reserved both ways in every block with the charge held at half (13 MWh of energy and of room are needed at τ = 0.25; 50 MWh of each are available). Every forecasting operator can achieve it.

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
| **Planned on a regression forecast (Stage 9)** | | |
| Forecast MAE (GBP/MWh) | 18.96 | 15.88 |
| LP profit after wear, paid real prices | 1,116,459 | 2,319,920 |
| Share of perfect-foresight profit | 60.1 % | **88.5 %** |
| NPV | −10.40m | **−0.14m** |
| IRR | −2.3 % | 7.9 % |

Spain's prices are lower on average but more spread within the day: solar drives the midday price to about 24 GBP/MWh on average and the evening peak follows. That regular "duck curve" earns a steadier monthly profit (the standard deviation of monthly profit is 22 % of its mean in Spain against 36 % in GB) and clears the investment hurdle under perfect foresight. Spain's spread (85.3) lies almost exactly at the break-even spread the GB sensitivity predicted (85.1), which supports the spread as the summary statistic. The naive rule does relatively better in Spain (smaller LP uplift), because a predictable shape is easy to trade.

The same regularity makes Spain's prices easy to forecast. The Stage 5 regression, fitted on Spain's 2024 quarter-hours (96 time-of-day effects, Madrid days), has a lower error than in GB and, more importantly, gets the *timing* right: the midday trough and evening peak fall at nearly the same hours each day. The forecasting battery keeps 88.5 % of the perfect-foresight profit against GB's 60 %. Spain's NPV falls from +2.27m to −0.14m GBP, an IRR of 7.9 % against the 8 % hurdle: **with a realistic forecast, Spanish arbitrage is at break-even, not clearly profitable.**

### 4.9 Revenue stacking in GB (Stage 9)

All stacked rows enforce the power sharing, the EFA blocks and the state-of-charge headroom of section 3.7. DC alone is the benchmark any operator can reach without a forecast.

![Revenue by source](../results/stacking_2025.png)

| GB 2025, DC at 2025 prices | Arbitrage | DC | Total revenue | NPV | IRR | Break-even capex (GBP/kW) |
|---|---:|---:|---:|---:|---:|---:|
| Forecast, arbitrage only | 1,579,017 | 0 | 1,579,017 | −10.40m | −2.3 % | 220 |
| Forecast, stacked | 641,231 | 2,237,414 | 2,878,645 | +0.11m | 8.1 % | 402 |
| Perfect foresight, arbitrage only | 2,369,244 | 0 | 2,369,244 | −4.01m | 4.5 % | 331 |
| Perfect foresight, stacked | 1,586,128 | 2,164,027 | 3,750,155 | +7.16m | 13.6 % | 524 |
| DC only, no trading | 0 | 2,813,286 | 2,813,286 | −0.41m | 7.7 % | 393 |

Three things stand out. First, DC is now the larger revenue source: stacking cuts the forecasting battery's arbitrage by 60 %, because power held for DC cannot also trade and charge held for DC cannot be cycled, yet total revenue rises 82 %. Second, for the forecasting operator, stacking adds only 65k GBP a year over simply holding DC all the time, and earns less DC revenue than DC alone. Its arbitrage is planned on a forecast, so each MW moved from DC to trading is a gamble with a 60 % hit rate; DC is a certain price known a day ahead. With perfect foresight stacking is worth 0.94m GBP a year over DC alone, so the gap is the value of the forecast, not of the LP. Third, the investment turns on a few percent: the forecasting operator's IRR is 7.7 % holding DC alone and 8.1 % stacked, against an 8 % hurdle, with break-even capex of 393 and 402 GBP/kW against the assumed 400.

### 4.10 If frequency response prices fall

DC is a small market (about 1.1 to 1.5 GW cleared per block) that new batteries are entering, so its prices are the riskiest input.

| DC prices | Forecast, stacked: NPV / IRR / BE capex | Perfect foresight, stacked: NPV / IRR | DC only: NPV / IRR / BE capex |
|---|---|---|---|
| 2025 level | +0.11m / 8.1 % / 402 | +7.16m / 13.6 % | −0.41m / 7.7 % / 393 |
| −25 % | −3.69m / 4.8 % / 336 | +3.19m / 10.6 % | −6.10m / 2.4 % / 295 |
| −50 % | −7.01m / 1.5 % / 279 | −0.20m / 7.8 % | −11.79m / −4.1 % / 196 |

A 25 % fall in DC prices takes 3.8m GBP off the forecasting battery's NPV; a 50 % fall makes even the perfect-foresight battery lose money. As DC prices fall the LP moves power back into arbitrage (forecast arbitrage revenue rises from 0.64m to 1.02m GBP), which softens the loss but cannot replace it. The −50 % case is not hypothetical: NESO's own results show DC Low averaging 1.4 to 2.0 GBP/MW/h and DC High 1.6 to 2.3 from late 2023 to mid 2024, about half of DC Low's 2025 level and three quarters of DC High's, and DC Low falling from 5.16 in the first quarter of 2025 to 2.32 a year later before recovering to about 4 in late 2026. 2025 was a good year for DC.

## 5. Limitations

* **DC delivery energy and state-of-energy rules are not modelled.** The battery is paid for availability; the energy it moves when frequency deviates, and NESO's rules for managing state of charge around it, are ignored. The 15-minute duration (τ) is a guess.
* **Price-taker in DC.** 50 MW is about 4 % of a DC block's cleared volume; offering it would lower the clearing price somewhat.
* **Balancing Mechanism and capacity market excluded,** as are Spain's balancing services (aFRR and others), so Spain is arbitrage only.
* **Five finance inputs are guesses** (power capex, O&M, fade, augmentation, discount rate). A 25 % capex error alone moves NPV by about 5.8m GBP.
* **One year of prices.** 2025 is one draw. The Monte Carlo holds its price level fixed and the volatility scenario holds its daily shape fixed; a gas-price shock or new storage would change both.
* **Price-taker.** The battery's own trades are assumed not to move prices. At 50 MW that is reasonable; for the fleet it is not.
* **Linear wear and the LP's wear charge** are simplifications; the wear charge is an assumed 10 GBP/MWh.
* **Exchange rate** for Spain is an assumed 0.85 GBP/EUR.

## 6. Conclusions

1. Optimisation matters: the LP earns 34 % more than a sensible rule on the same prices.
2. Information matters more: planning on a good forecast keeps only 60 % of the perfect-foresight profit. Perfect information is worth about 0.74m GBP a year to one 50 MW battery.
3. **On day-ahead arbitrage alone, a GB battery did not pay in 2025:** NPV −10.4m GBP for a forecasting operator, with no simulated path above zero.
4. **The condition for profitability is an average daily spread of about 85 GBP/MWh (perfect foresight) to 112 GBP/MWh (forecasting) at 400 GBP/kW**, or a capex of 220 to 330 GBP/kW at GB 2025 spreads. Spain in 2025 was at the first threshold; GB was below both.
5. Shorter batteries suffer least when spreads come from one daily peak; longer durations need multiple peaks or multi-day swings to pay for their energy capex.

6. **Spain with a realistic forecast is at break-even** (NPV −0.14m GBP, IRR 7.9 %): its regular solar shape lets a simple forecast keep 88 % of the perfect-foresight profit.
7. **Stacking Dynamic Containment transforms the GB case, but only at 2025 DC prices.** Holding DC alone already earns more than perfect arbitrage (2.81m GBP a year) and gives an IRR of 7.7 %. Stacking with forecast-based arbitrage reaches +0.1m GBP NPV (IRR 8.1 %), only 65k GBP a year better than DC alone once the battery keeps the charge to deliver its reserve. A 25 % fall in DC prices turns every forecasting case negative.

### Is it investable?

At the assumed 400 GBP/kW, 15-year life and 8 % real hurdle rate:

* **Merchant arbitrage alone: no, anywhere.** GB loses 10.4m GBP for a forecasting operator. Spain is at break-even, so it is investable only with a slightly lower capex (below about 397 GBP/kW) or a hurdle below 7.9 %.
* **GB with DC: at break-even, and only under a specific belief about DC prices.** At 2025 DC prices DC alone sits 0.4m GBP below zero and the stacked forecasting case 0.1m GBP above it. An investor needs to believe DC prices stay near 2025 levels for 15 years, in a market whose prices halved and doubled within two years and which every new battery competes in.
* **Where it does work:** with DC prices holding, a capex below about 393 GBP/kW (DC alone, certain) or 402 GBP/kW (stacked with forecast arbitrage), or a cost of capital below 7.7 %, for example with a contracted floor such as a revenue cap-and-floor or a tolling agreement that lowers the hurdle. Without DC, GB needs capex near 220 GBP/kW or spreads 50 % wider.

The honest one-line answer: **a 2-hour battery in 2025 was not a robust merchant investment in either market; GB's case depends on frequency-response prices that are already falling back, Spain's on capex or financing slightly better than assumed.** The result that would change this is a fall in capex. Each 10 % cut moves NPV by about 2.3m GBP, more than any revenue upside short of DC holding its 2025 price.

## Reproducing

```bash
pip install -r requirements.txt
python src/backtest.py && python src/forecast.py && python src/uncertainty.py
python src/finance.py && python src/sensitivity.py && python src/markets.py
python src/stacking.py
```

or `python src/rebuild.py` for everything.

Code structure: [ARCHITECTURE.md](ARCHITECTURE.md). Known issues: [../TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md).
