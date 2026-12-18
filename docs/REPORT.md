# When does a grid-scale battery pay? Arbitrage and frequency response in Great Britain and Spain, 2024 and 2025

## Abstract

This study asks under what market conditions a grid-scale battery earns enough to justify its capital cost. A linear programme schedules a 50 MW / 100 MWh lithium-ion battery (90 % round trip) against every half-hour of GB day-ahead prices in 2024 and 2025 and every quarter-hour of Spain in 2025, alone (arbitrage only) or with GB Dynamic Containment (DC) frequency response stacked in the same LP, with the state of charge kept high and low enough to deliver the reserve. A realistic operator plans each day on a forecast fitted on the year before and is paid the real prices; perfect foresight is the upper bound. Capex (390 GBP/kW), the wear charge, fade, augmentation, the 8.9 % real hurdle rate (CEPA for DESNZ) and DC's 15-minute delivery duration are taken from published sources.

**GB arbitrage alone does not pay in either year.** The forecasting battery's NPV is −11.7m GBP in 2025 and −12.7m in 2024; even perfect foresight gives −5.6m and −7.6m. P(NPV > 0) is 0 % whether revenue risk comes from forecast errors or from the 2024 to 2025 range of price levels. Arbitrage breaks even at an average daily spread of about 120 GBP/MWh for a forecasting operator and 90 GBP/MWh with perfect foresight, in both years, against 73 (2025) and 66 (2024); or at a capex of 175 to 191 GBP/kW (forecast) or 261 to 295 GBP/kW (perfect foresight).

**Stacking DC transforms the case but does not make it robust.** In 2025 the forecasting battery reaches NPV −1.1m GBP (IRR 7.9 %, break-even capex 371 GBP/kW) and the perfectly informed one +4.5m (12.8 %). In 2024, when DC prices were 35 % lower, both lose money (−6.5m and −2.0m). Drawing price levels from 2024 to 2025, the stacked forecasting battery has P(NPV > 0) of 0 % with independent years and 21.5 % if one level holds for the whole life; perfect foresight 100 % and 92.9 %.

**Spain**, with wider and more regular daily spreads (86 GBP/MWh), pays with perfect foresight (+0.45m GBP, IRR 9.3 %) and keeps 88 % of that profit on a forecast against 57 % in GB, but still falls short (−1.9m GBP, IRR 7.1 %).

The answer: **a 2-hour battery at 390 GBP/kW does not pay on day-ahead arbitrage in GB or Spain in 2024 or 2025. In GB it comes close only by stacking frequency response at 2025 DC prices, and then only with near-perfect price information or a capex below about 370 GBP/kW.** Three inputs remain guesses (fixed O&M, round-trip efficiency, the design size); moving any by ±25 % changes none of these conclusions except one: a 1.5-hour design (75 MWh) turns the stacked forecasting case positive in 2025 (+2.0m GBP), because DC pays per MW and extra energy is then idle capital.

## 1. Question and scope

Batteries make money from price arbitrage by charging when electricity is cheap and discharging when it is dear. Each MWh cycled loses about 10 % of its energy and wears the cells, so a cycle pays only if the sale price, after losses and wear, beats the purchase price. The research question is whether the price differences in real markets, and the frequency-response payments a battery can earn alongside them, are large enough to repay the capital.

The model covers day-ahead arbitrage in GB and Spain and, in GB, Dynamic Containment, the largest frequency-response service. The Balancing Mechanism, the capacity market, Dynamic Regulation and Moderation, and Spain's balancing services are outside it. Cornwall Insight put total 2-hour GB revenues at about 96 GBP/kW in 2025, so the arbitrage modelled here (30 to 47 GBP/kW) is a part of the market, and stacked DC (59 to 74 GBP/kW) the larger part.

## 2. Data

| Market | Source | Resolution | Period |
|---|---|---|---|
| GB | Elexon Insights API, Market Index Data (APXMIDP provider) | 30 minutes | 2023 (to fit the 2024 forecast), 2024 and 2025 |
| Spain | OMIE day-ahead marginal price files (`marginalpdbc`) | hourly to 30 Sep 2025, 15 minutes after | 2024 (to fit the forecast) and 2025 |
| GB Dynamic Containment | NESO data portal, EAC auction results (Results Summary, FY2023 to FY2025 archives), DC Low and DC High clearing prices | 4-hour EFA blocks | November 2023 to 2025 |

GB timestamps are stored in UTC and days are cut in London time, so clock-change days have 46 or 50 periods. Gaps of up to two hours are interpolated; two GB days (28 and 29 June 2025) have longer gaps and are left idle. When DC is stacked, days are EFA days (23:00 to 23:00 local) so that every 4-hour EFA block lies inside one day. Spanish hourly prices are repeated four times onto a 15-minute grid, which is exact, and converted to GBP at 0.8568 GBP/EUR, the ECB's 2025 average.

| | GB 2024 | GB 2025 | Spain 2025 |
|---|---:|---:|---:|
| Mean price (GBP/MWh) | 71.4 | 79.9 | 55.9 |
| Average daily spread, max − min (GBP/MWh) | 65.6 | 73.2 | 86.0 |
| Negative half-hours | 495 | 489 | |
| Mean DC Low + DC High (GBP/MW/h) | 4.16 | 6.42 | |

## 3. Method

### 3.1 Scheduling: a linear programme

For each day with periods t of length Δt, the decision variables are charging power c_t, discharging power d_t and state of charge s_t. The LP maximises

  Σ_t ( p_t (d_t − c_t) − k d_t ) Δt

subject to the energy balance s_t = s_{t−1} + η_c c_t Δt − d_t Δt / η_d, power limits 0 ≤ c_t, d_t ≤ 50 MW and capacity limits 0 ≤ s_t ≤ 100 MWh, with η_c = η_d = √0.9. Every term is linear, so the solver (HiGHS) returns the global optimum. The year is run day by day, with each day's closing charge carried into the next.

**Wear charge.** k = 12.3 GBP/MWh discharged is derived, not assumed: the energy capex (140 GBP/kWh) times the 40 % of capacity an LFP cell loses over its life, divided by its cycle life (4,800 full cycles, PNNL 2022) and η_d. It is the cost of the capacity one MWh of discharge uses up, which the finance model replaces by augmentation. It is a dispatch penalty, not cash.

**No simultaneous charge and discharge.** Charging and discharging in the same period wastes energy, which pays only when prices are very negative: the wear charge rules it out while p_t > −k η_rt / (1 − η_rt) = −111 GBP/MWh. Below that, or with a lower k, it can still happen, so on any day where the LP's answer does both the day is solved again as a mixed-integer programme with one binary variable per period (charge or discharge, not both). At the base wear charge no 2024 or 2025 schedule needs it; the wear sweep's k = 0 and k = 5 runs did.

**Baseline.** A rule marks the n cheapest and n dearest periods of the day (n is enough to fill the battery), keeps the pairs where a cycle pays after losses and wear, and trades them in time order at full power.

**Value of charge at midnight.** Giving the LP a value for energy left at the end of the day (a forecast mean price × η_d, or the forecast shadow price of charge) lowered 2025 profit by about 49,000 GBP; even the real next day's shadow price, which no trader can know, adds only 23,000 GBP (1.3 %). No value is used.

### 3.2 Forecasting

A schedule for day D is committed on D−1, so a forecast may use prices up to the end of D−1 only. Two forecasts:

* **Naive:** the price at the same time one week earlier.
* **Regression** (ordinary least squares): price = b₁ × (same time yesterday) + b₂ × (same time last week) + b₃ × (yesterday's mean) + time-of-day effects (48 in GB, 96 in Spain) + 6 weekday effects.

On a 25-hour day a 24-hour lag would land inside the unknown day; that lag falls back one more day, and a test changes every unknown price and checks the forecast does not move. The regression is fitted once on the year before the traded year. A monthly refit on the last 365 days was tested (section 4.2) and rejected.

### 3.3 Value of perfect information

The LP plans each day on a forecast; the schedule is carried out and paid the real prices. Perfect-foresight profit minus this profit is the value of perfect information: the most any better forecast could add.

### 3.4 Monte Carlo over forecast errors

A simulated year is the regression forecast plus 2025 forecast errors resampled in whole weeks (a block bootstrap, which keeps the shape of errors within a day and their persistence across days). The schedule was fixed before prices were known, so each simulated year only re-prices it. This holds the price level at 2025's; section 3.9 varies it.

### 3.5 Investment appraisal

Cash flows are in real GBP: capex in year 0 (140 GBP/kWh + 110 GBP/kW, 390 GBP/kW for a 2-hour battery, from BNEF and Modo Energy), then 15 years of net revenue (sales − purchases + DC availability) less fixed O&M (1.5 % of capex a year). Capacity fades 3 % a year (one full cycle a day on PNNL's LFP cycle life) and is restored in year 9, when it would fall below 80 %, at 78 % of today's energy capex (NREL's mid cost projection for 2034). Revenue scales with usable capacity. NPV is discounted at 8.9 % real, the CEPA/DESNZ 2025 hurdle rate for largely merchant lithium batteries (range 7.3 to 10.6 %); IRR solves NPV = 0; LCOS = (capex + PV of running and charging costs) ÷ PV of MWh discharged. Every assumption, its source and its status is in `config/assumptions.toml`.

### 3.6 Sensitivity and break-evens

A tornado moves six inputs one at a time. Price volatility is scaled about each day's mean, p′ = m_D + f (p − m_D), which keeps every day's average and multiplies every daily spread by f. NPV is linear in a common capex scale, so the break-even capex is solved exactly; the break-even spread solves NPV(f) = 0 with the LP re-run at each f (DC prices are not scaled).

### 3.7 Revenue stacking: arbitrage plus Dynamic Containment

DC pays a battery for standing ready to respond to frequency deviations within a second. NESO buys it day-ahead in 4-hour EFA blocks, as two products: **DC Low** (discharge when frequency falls) and **DC High** (charge when it rises). The clearing price π is in GBP per MW of availability per hour. In 2025 DC Low averaged 3.92 and DC High 2.50 GBP/MW/h, so 50 MW held in both all year would earn 2.81m GBP: more than perfect-foresight arbitrage.

The LP gains two variables per period, reserved power r^L_t and r^H_t, and maximises

  Σ_t ( p_t (d_t − c_t) − k d_t + π^L_t r^L_t + π^H_t r^H_t ) Δt

subject to the arbitrage constraints and:

* **Power.** A full DC Low call adds r^L_t to whatever the battery is already discharging: d_t + r^L_t ≤ P. Likewise c_t + r^H_t ≤ P. (Conservative: a battery that is charging could also respond by stopping.)
* **Blocks.** r_t is constant within an EFA block. The LP runs on EFA days (23:00 to 23:00), so block 1 (23:00 to 03:00) is never split across two days.
* **State-of-charge headroom.** The battery must be able to deliver its reserve for τ = 0.25 h, the 15 minutes in NESO's DC service terms. Delivering r^L for τ hours takes r^L τ / η_d MWh out of the store, so that much must be in it; absorbing r^H for τ hours puts η_c r^H τ MWh in, so that much room must be free:

  r^L_t τ / η_d ≤ s,     s + η_c r^H_t τ ≤ E,     for s = s_{t−1} and s = s_t.

  The charge moves in a straight line within a period, so its lowest and highest points are the period's ends; checking both ends covers every moment. At t = 0, s_{−1} is the known starting charge and moves to the right-hand side. All four rows are linear, so the problem stays an LP.

Availability is paid for readiness; the small amount of energy actually delivered when frequency moves is not modelled. The forecasting strategy plans on the regression forecast of power prices and on yesterday's DC price for the same half-hour (persistence), and is paid the real prices of both.

**What the headroom costs, and a floor.** Enforcing the headroom lowers perfect-foresight stacked revenue in 2025 by 0.48m GBP a year (3.70m against 4.18m without it): a battery holding DC Low must keep energy back and one holding DC High must keep room free, so it cannot run to empty or full in the same blocks. DC alone, with full power reserved both ways and the charge held at half (13 MWh of energy and of room needed; 50 MWh of each available), is feasible in the stacked LP and so a lower bound that needs no forecast.

### 3.8 Another year

Every case (arbitrage only and stacked, perfect foresight and forecast) is also run on 2024, with 2024's prices, DC prices and daily shapes and a forecast fitted on 2023, and its NPV, IRR, break-even capex and break-even spread computed the same way.

### 3.9 Monte Carlo over the price level

Each simulated year takes a whole year of history: a window of 365 consecutive days from 2024 to 2025 (367 windows). Its spread level is the window's mean daily spread over 2025's, and its DC level the window's mean DC price over 2025's, drawn from the same window so that their correlation (0.88) is kept. The year's revenue is the LP's 2025 revenue with every daily spread scaled by the spread level and DC prices by the DC level, re-optimised (forecast refitted, schedule re-planned) on a 3 × 3 grid of levels and interpolated linearly, which is within 0.3 % of a direct run. Revenue paths are built with each year an independent window, or one window for the whole life. Two years of history bound the range: spread levels run from 0.90 to 1.08 of 2025's and DC levels from 0.65 to 1.06.

## 4. Results

### 4.1 Optimisation (perfect foresight)

| | GB 2025 | GB 2024 |
|---|---:|---:|
| LP profit after wear (GBP) | 1,742,032 | 1,479,915 |
| Naive rule profit (GBP) | 1,317,598 | 1,089,163 |
| LP uplift | +32.2 % | +35.9 % |
| LP equivalent full cycles | 509 | 502 |

| Wear charge (GBP/MWh) | LP 2025 | Naive 2025 | Uplift |
|---:|---:|---:|---:|
| 0 | 2,442,807 | 1,694,169 | 44.2 % |
| 5 | 2,128,405 | 1,540,598 | 38.2 % |
| 10 | 1,856,510 | 1,387,910 | 33.8 % |
| 12.3 (base) | 1,742,032 | 1,317,598 | 32.2 % |
| 20 | 1,404,456 | 1,092,204 | 28.6 % |

The LP's advantage comes from shallow extra cycles and from timing the evening peak; dearer wear removes the shallow cycles, so the uplift narrows. At k = 0 and 5 the plain LP burned energy at negative prices; with the binary fallback those runs earn 3,220 and 117 GBP less than before, and no run charges and discharges at once.

### 4.2 Forecasts

| Forecast | Fit Jan–Sep 2025, test Oct–Dec: MAE / RMSE | Fit 2024, test 2025: MAE / RMSE |
|---|---:|---:|
| Naive | 22.12 / 32.03 | 26.39 / 48.46 |
| Regression | 16.35 / 22.50 | 18.95 / 35.35 |

(GBP/MWh.) The regression cuts both errors by about a quarter. Fitted on 2024, most of its weight is on yesterday's mean level (0.42), then yesterday's same time (0.21), then last week (0.12).

**Refitting monthly does not help.** Refitted at the start of each month on the last 365 days, the regression removes most of the level bias of the fit-once model (mean error +2.26 → −0.96 GBP/MWh) but its MAE rises (GB 18.95 → 19.20, Spain 16.01 → 16.15) and the GB battery planned on it earns 10.6 % less (884,669 against 989,408 GBP). Each refit leans on the most recent months, which tilts the time-of-day effects towards the season just ended; the battery's profit depends on timing, not on the level. The fit-once model is kept.

![Forecasts against actual prices](../results/forecast_2025_week.png)

### 4.3 What forecasting costs

| GB 2025, LP plans on | Profit, paid real prices (GBP) | Share of perfect foresight |
|---|---:|---:|
| Real prices | 1,742,032 | 100 % |
| Regression forecast | 989,408 | 56.8 % |
| Naive forecast | 819,752 | 47.1 % |

The value of perfect information is 0.75m GBP a year. A 28 % better forecast (MAE) raises captured profit by 10 percentage points; the battery's profit depends on getting the *timing* of the daily extremes right, which an average error measure only partly captures.

### 4.4 Revenue uncertainty from forecast errors

Over 1,000 simulated years the forecasting battery earns a mean of 0.95m GBP after wear (5th percentile 0.80m, 95th 1.11m). The real 2025 outcome, 0.99m, sits at the 69th percentile.

![Monte Carlo histogram](../results/uncertainty_2025_histogram.png)

### 4.5 Investment case, arbitrage only (GB 2025)

| Revenue from | Net revenue a year | NPV | IRR | Payback | LCOS | Average sale price |
|---|---:|---:|---:|---:|---:|---:|
| Regression forecast | 1,514,542 | −11.71m | −4.1 % | never | 140.8 | 103.9 |
| Perfect foresight | 2,336,193 | −5.60m | 3.4 % | 11.8 years | 125.6 | 109.9 |

The LCOS, the break-even average sale price, is above what the battery achieves in both cases. Over 10,000 revenue paths drawn from the forecast-error Monte Carlo, P(NPV > 0) is 0 %, whether yearly draws are independent (NPV 5th to 95th percentile −12.35m to −11.70m) or one draw is held for the whole life (−13.10m to −10.82m).

### 4.6 Sensitivity (forecasting battery, arbitrage only)

![Tornado chart](../results/tornado_2025.png)

| Input | Low → NPV | High → NPV |
|---|---|---|
| Duration | 1 h → −8.38m | 4 h → −21.97m |
| Capex | 75 % → −5.97m | 125 % → −17.45m |
| Price volatility | spreads ×0.75 → −15.95m | ×1.25 → −7.08m |
| Wear charge in the LP | 5 → −10.49m | 30 → −15.74m |
| Round-trip efficiency | 85 % → −13.72m | 95 % → −9.26m |
| Discount rate | 7.3 % → −10.98m | 10.6 % → −12.38m |

Duration, capex and volatility dominate. Duration cuts the "wrong" way for longer batteries: a 4-hour battery doubles the energy capex but finds few extra profitable hours in a day with one main peak, so a 1-hour battery loses least. No single change within these ranges turns NPV positive. Each 10 % of capex moves NPV by 2.3m GBP.

### 4.7 Break-evens

![Break-even capex against spread](../results/break_even_2025.png)

| Arbitrage only | Break-even capex at the year's spreads (GBP/kW) | Break-even average daily spread (GBP/MWh) |
|---|---:|---:|
| Forecast, 2025 | 191 | 119.6 (×1.63) |
| Forecast, 2024 | 175 | 120.8 (×1.84) |
| Perfect foresight, 2025 | 295 | 91.3 (×1.25) |
| Perfect foresight, 2024 | 261 | 89.2 (×1.36) |

The base capex is 390 GBP/kW; GB's average daily spread was 73.2 GBP/MWh in 2025 and 65.6 in 2024. The break-even spread is almost the same in both years (about 120 for a forecasting operator, 90 with perfect foresight), although the years differ in level, volatility and shape. That stability is what makes the average daily spread a useful summary of whether arbitrage pays. Break-even capex rises almost linearly with spread: each extra 10 GBP/MWh is worth about 42 GBP/kW of capex for the forecasting battery and 53 GBP/kW for the perfectly informed one.

### 4.8 GB against Spain (2025, arbitrage only)

![GB against Spain](../results/markets_2025.png)

| 2025 | GB | Spain |
|---|---:|---:|
| Mean price (GBP/MWh) | 79.9 | 55.9 |
| Average daily spread (GBP/MWh) | 73.2 | 86.0 |
| **Perfect foresight** | | |
| LP profit after wear (GBP) | 1,742,032 | 2,526,691 |
| LP uplift over naive rule | 32.2 % | 24.8 % |
| NPV | −5.60m | **+0.45m** |
| IRR | 3.4 % | 9.3 % |
| LCOS vs average sale price | 125.6 vs 109.9 | 94.4 vs 95.6 |
| **Planned on a regression forecast** | | |
| Forecast MAE (GBP/MWh) | 18.96 | 16.01 |
| LP profit after wear, paid real prices | 989,408 | 2,218,591 |
| Share of perfect-foresight profit | 56.8 % | **87.8 %** |
| NPV | −11.71m | −1.92m |
| IRR | −4.1 % | 7.1 % |

Spain's prices are lower on average but more spread within the day: solar drives a deep midday trough and the evening peak follows. That regular "duck curve" clears the 8.9 % hurdle under perfect foresight, and its spread (86.0) lies close to the perfect-foresight break-even spread found for GB (89 to 91), which again supports the spread as the summary statistic. The naive rule does relatively better in Spain (smaller LP uplift), because a predictable shape is easy to trade.

The same regularity makes Spain's prices easy to forecast. The regression, fitted on Spain's 2024 quarter-hours, gets the *timing* right: the forecasting battery keeps 87.8 % of the perfect-foresight profit against GB's 56.8 %. Even so, Spain's NPV falls to −1.92m GBP, an IRR of 7.1 % against the 8.9 % hurdle: **with a realistic forecast, Spanish arbitrage does not quite pay.**

### 4.9 Revenue stacking in GB

All stacked rows enforce the state-of-charge headroom (section 3.7) on EFA days.

![Revenue by source](../results/stacking_2025.png)

| GB 2025, DC at 2025 prices | Arbitrage | DC | Total revenue | NPV | IRR | Break-even capex (GBP/kW) |
|---|---:|---:|---:|---:|---:|---:|
| Forecast, arbitrage only | 1,514,542 | 0 | 1,514,542 | −11.71m | −4.1 % | 191 |
| Forecast, stacked | 797,171 | 2,142,644 | 2,939,815 | −1.12m | 7.9 % | 371 |
| Perfect foresight, arbitrage only | 2,336,193 | 0 | 2,336,193 | −5.60m | 3.4 % | 295 |
| Perfect foresight, stacked | 1,652,330 | 2,048,669 | 3,700,999 | +4.54m | 12.8 % | 467 |
| DC only, no trading (floor) | 0 | 2,813,356 | 2,813,356 | −2.06m | 7.0 % | 355 |

Three things stand out. First, DC is the larger revenue source: stacking cuts the forecasting battery's arbitrage by 47 %, because power and charge held for DC cannot also trade, yet total revenue rises by 94 %. Second, for the forecasting operator, stacking adds only 0.13m GBP a year over simply holding DC all the time. Its arbitrage is planned on a forecast, so each MW moved from DC to trading is a gamble with a 57 % hit rate; DC is a price known a day ahead. Third, the investment turns on a few percent: the stacked forecasting battery's IRR is 7.9 % against an 8.9 % hurdle, and it breaks even at a capex 5 % below the base.

### 4.10 If frequency response prices fall

DC is a small market (about 1.1 to 1.5 GW cleared per block) that new batteries are entering, so its prices are the riskiest input.

| DC prices | Forecast, stacked: NPV / IRR / BE capex | Perfect foresight, stacked: NPV / IRR / BE capex | DC only (floor): NPV / IRR / BE capex |
|---|---|---|---|
| 2025 level | −1.12m / 7.9 % / 371 | +4.54m / 12.8 % / 467 | −2.06m / 7.0 % / 355 |
| −25 % | −4.61m / 4.5 % / 312 | +0.98m / 9.8 % / 407 | −7.29m / 1.6 % / 266 |
| −50 % | −8.10m / 0.6 % / 252 | −2.02m / 7.0 % / 356 | −12.51m / −5.3 % / 178 |

A 25 % fall leaves only the perfectly informed battery above zero; a 50 % fall puts every case below it. These are not hypothetical: in the first three quarters of 2024 DC Low averaged 1.4 to 2.0 GBP/MW/h, about half its 2025 average of 3.9, and DC Low + High averaged 4.16 GBP/MW/h against 6.42 in 2025, 35 % lower. 2025 was a good year for DC.

### 4.11 2024 against 2025

| Year | Case | Strategy | Spread | Net revenue | NPV | IRR | BE capex | BE spread |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 2024 | Arbitrage only | Forecast | 65.6 | 1,384,489 | −12.68m | −5.6 % | 175 | 120.8 |
| 2024 | Arbitrage only | Perfect foresight | 65.6 | 2,065,586 | −7.62m | 1.2 % | 261 | 89.2 |
| 2024 | Stacked | Forecast | 65.6 | 2,221,646 | −6.46m | 2.5 % | 280 | 103.5 |
| 2024 | Stacked | Perfect foresight | 65.6 | 2,815,933 | −2.04m | 7.0 % | 355 | 73.6 |
| 2025 | Arbitrage only | Forecast | 73.2 | 1,514,542 | −11.71m | −4.1 % | 191 | 119.6 |
| 2025 | Arbitrage only | Perfect foresight | 73.2 | 2,336,193 | −5.60m | 3.4 % | 295 | 91.3 |
| 2025 | Stacked | Forecast | 73.2 | 2,939,815 | −1.12m | 7.9 % | 371 | 81.1 |
| 2025 | Stacked | Perfect foresight | 73.2 | 3,700,999 | +4.54m | 12.8 % | 467 | 51.0 |

(Spreads in GBP/MWh, break-even capex in GBP/kW, base 390.) The conclusion holds in both years for every arbitrage-only case and for the forecasting stacked battery: none pays. The one positive result, perfect-foresight stacking, holds in 2025 only; in 2024 it needed a capex below 355 GBP/kW or an average daily spread of 73.6 GBP/MWh, 12 % above 2024's. The stacked break-even spread moves much more between years than the arbitrage one, because it depends on the DC price level that the spread scaling leaves fixed.

### 4.12 Price-level risk

![NPV at 2024 to 2025 price levels](../results/level_npv_2025.png)

| GB, at 2024 to 2025 price levels | Revenue paths | Mean NPV | 5th to 95th percentile | P(NPV > 0) |
|---|---|---:|---|---:|
| Arbitrage only, forecast | independent years | −11.14m | −11.47m to −10.85m | 0.0 % |
| | one level for life | −11.13m | −12.52m to −10.39m | 0.0 % |
| Arbitrage only, perfect foresight | independent years | −4.93m | −5.35m to −4.57m | 0.0 % |
| | one level for life | −4.92m | −6.68m to −4.02m | 0.0 % |
| Stacked, forecast | independent years | −1.93m | −2.92m to −1.04m | 0.0 % |
| | one level for life | −1.92m | −6.17m to +0.28m | 21.5 % |
| Stacked, perfect foresight | independent years | +3.96m | +2.86m to +4.94m | 100.0 % |
| | one level for life | +3.97m | −0.74m to +6.38m | 92.9 % |

Arbitrage alone never pays at any price level seen in 2024 or 2025. The stacked forecasting battery pays only if one of the higher-DC windows, those close to 2025, persists for the whole life (21.5 % of paths). The mean stacked NPVs are below the 2025 values because most windows include part of 2024, when DC prices were lower.

### 4.13 The inputs that are still guesses

Three inputs have no source on the model's basis (`config/assumptions.toml`, status `guess`):

* **Fixed O&M (1.5 % of capex a year).** Published values are on other bases: NREL ATB 4 % including augmentation, which is modelled separately here; PNNL 0.43 % for routine US maintenance only, without GB insurance, business rates, land and network charges.
* **Round-trip efficiency (90 %).** NREL ATB 2023 uses 85 % for a whole system; 90 % is a guess at a new system before auxiliary loads.
* **The design, 50 MW / 100 MWh.** A study choice, not an estimate.

Each moved by ±25 % (for efficiency, ±25 % of the losses, 1 − η, since 90 % × 1.25 is impossible: η = 87.5 % or 92.5 %), GB 2025 NPV:

| Input moved | Arbitrage only, forecast | Arbitrage only, perfect foresight | Stacked, forecast | Stacked, perfect foresight |
|---|---|---|---|---|
| Base | −11.71m | −5.60m | −1.12m | +4.54m |
| Fixed O&M −25 % / +25 % | −11.12m / −12.30m | −5.01m / −6.20m | −0.53m / −1.71m | +5.13m / +3.95m |
| Round-trip losses −25 % / +25 % | −10.44m / −12.71m | −4.46m / −6.67m | −0.51m / −1.89m | +5.23m / +3.87m |
| Design size (power and energy) −25 % / +25 % | −8.78m / −14.64m | −4.20m / −7.01m | −0.84m / −1.40m | +3.40m / +5.67m |
| Energy at fixed power −25 % / +25 % | −9.90m / −13.75m | −5.05m / −6.63m | **+1.98m** / −4.20m | +6.08m / +2.80m |

No ±25 % move in O&M, efficiency or overall size changes the sign of any case. The design's *duration* does: at 75 MWh (1.5 hours) the stacked forecasting battery has a positive NPV, because DC is paid per MW of availability and needs only 13 MWh of headroom each way at τ = 0.25 h, so energy beyond what arbitrage uses is idle capital. A stacking project would be built shorter than 2 hours; this study did not optimise duration.

## 5. Limitations

* **DC delivery energy and state-of-energy rules are not modelled.** The battery is paid for availability; the energy it moves when frequency deviates, and NESO's rules for recovering state of charge, are ignored.
* **Price-taker.** 50 MW is about 4 % of a DC block's cleared volume and small against the day-ahead market; offering it would move prices somewhat.
* **Balancing Mechanism and capacity market excluded,** as are Spain's balancing services, so Spain is arbitrage only and GB revenue is incomplete.
* **Three inputs are still guesses** (section 4.13): fixed O&M, round-trip efficiency and the design size.
* **Two years of prices.** 2024 and 2025 are similar years. The price-level Monte Carlo cannot produce a year more extreme than they were: the 2022 gas crisis (much wider spreads) and the pre-2021 market (narrower spreads, no DC) lie outside its range. The volatility scenario keeps each year's daily shape.
* **One fade rate for every strategy.** Capacity fades 3 % a year for all strategies, although perfect-foresight and stacked schedules cycle at different rates.
* **The DC forecast is persistence** (yesterday's price), and 1 January plans with no DC price; a better DC forecast would raise stacked forecasting revenue.
* **Linear wear.** The wear charge and fade are linear in throughput; real degradation also depends on depth, temperature and calendar time.

## 6. Conclusions

1. **Optimisation matters:** the LP earns 32 to 36 % more than a sensible rule on the same prices.
2. **Information matters more:** planning on a good forecast keeps 57 % of the perfect-foresight profit in GB and 88 % in Spain. Perfect information is worth 0.75m GBP a year to one 50 MW GB battery. Refitting the forecast monthly lowers its level error but raises its timing error and loses 11 % of profit.
3. **Arbitrage alone does not pay in GB, in either year.** A forecasting operator loses 11.7m GBP (2025) or 12.7m (2024); with perfect foresight 5.6m or 7.6m. P(NPV > 0) is 0 % under forecast-error risk and under 2024 to 2025 price-level risk.
4. **The condition for arbitrage to pay is an average daily spread of about 120 GBP/MWh for a forecasting operator, or 90 GBP/MWh with perfect foresight, at 390 GBP/kW**, the same in both years; or a capex of 175 to 191 GBP/kW (forecast) or 261 to 295 GBP/kW (perfect foresight) at the spreads of 2024 and 2025. GB's spreads (66 and 73) were below both thresholds; Spain's (86) close to the second.
5. **Spain pays with perfect foresight** (NPV +0.45m GBP, IRR 9.3 %) **but not on a forecast** (−1.92m, 7.1 %), despite keeping 88 % of the profit.
6. **Stacking Dynamic Containment nearly closes the gap in GB, at 2025 DC prices only.** The forecasting battery reaches −1.12m GBP (IRR 7.9 %, break-even capex 371 GBP/kW) and the perfectly informed one +4.54m (12.8 %). At 2024 DC prices, 35 % lower, both lose money. Across 2024 to 2025 price levels, P(NPV > 0) for the stacked forecasting battery is 0 % (independent years) to 21.5 % (one level for life).
7. **Shorter batteries suit both revenue streams.** A 1-hour battery loses least on arbitrage, and with DC stacked a 1.5-hour battery turns the forecasting case positive (+1.98m GBP in 2025).

### Is it investable?

At 390 GBP/kW, a 15-year life and the 8.9 % CEPA hurdle rate:

* **Merchant arbitrage alone: no, in GB or Spain, in 2024 or 2025.** Only a perfectly informed Spanish operator clears the hurdle.
* **GB with DC: not as specified, and only marginally at 2025 DC prices.** The stacked forecasting battery is 1.1m GBP short in 2025 and 6.5m short in 2024. Investing means believing DC prices stay near their 2025 level for 15 years, in a market whose prices were a third lower only a year earlier, and which every new battery enters.
* **Where it does work:** a capex below about 370 GBP/kW with 2025 DC prices holding; a shorter (about 1.5-hour) design for a stacking project; a cost of capital below 7.9 %, for example under a cap-and-floor or tolling contract; or an operator whose day-ahead forecasts capture far more than 57 % of the perfect-foresight profit.

The honest one-line answer: **a 2-hour battery was not a robust merchant investment in either market in either year. Arbitrage needs spreads about 60 % wider than GB had; stacking frequency response gets close only at 2025's DC prices, and becomes positive only with a shorter design, cheaper capital, or near-perfect information.**

## Reproducing

```bash
pip install -r requirements.txt
python src/rebuild.py
```

`rebuild.py` empties `results/` and runs every script in order (about four minutes). Each script can also be run on its own; the commands are in the README.

Code structure: [ARCHITECTURE.md](ARCHITECTURE.md). Known issues: [../TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md).
