# Battery Energy Trading Optimisation: project plan

**Research question:** Under what market conditions does a grid-scale battery in Great Britain (and Spain, for comparison) earn enough from price arbitrage to justify its capital cost?

**Rough size:** 8 stages, about 10 to 14 weeks at 4 to 6 hours a week. *(Guess: depends on how much you already know of Python.)*

Items marked **[guess]** are my estimates, not checked facts. Verify them as you go.

---

## The stages

### Stage 1. Research the market (week 1)
Learn just enough to explain these in your own words:
- **Day-ahead auction:** prices for every period of tomorrow are set today in one auction. GB trades in half-hours; Spain (OMIE) moved from hourly to **15-minute** periods in October 2025.
- **Why prices move:** demand peaks morning and evening; solar pushes midday prices down (strongly in Spain); wind makes GB prices volatile; gas usually sets the price at the margin.
- **Battery basics:** power (MW) versus energy (MWh); a "50 MW / 100 MWh" battery is "2-hour". Round-trip efficiency for lithium-ion is about 85 to 90 %. **[guess, check against a manufacturer datasheet]**
- **Revenue stacking:** real GB batteries earn from arbitrage *and* grid services (Dynamic Containment etc.). You model arbitrage only; say so as a stated limitation.

Output: a one-page summary in your own words. This becomes the introduction of your write-up.

### Stage 2. Mathematical model of the battery (week 2)
Let period length be Δt hours, charge power c_t ≥ 0, discharge power d_t ≥ 0, state of charge s_t (MWh).

Energy balance (the core equation):

  s_t = s_{t−1} + η_c · c_t · Δt − d_t · Δt / η_d

with η_c · η_d = η_rt (round-trip efficiency). Note the asymmetry: losses on charging *reduce* energy stored; losses on discharging mean you must take *more* out of the battery than you sell.

Limits: 0 ≤ c_t, d_t ≤ P_max and 0 ≤ s_t ≤ E_max.

**Exercise:** derive why a single buy-then-sell cycle is only profitable if p_sell · η_rt > p_buy. This is your first "result" and it explains much of what the optimiser does.

### Stage 3. Collect data (weeks 2 to 3)
See the data table below. Aim for at least 3 full years so you have calm years (2019), crisis years (2022) and recent years. Save to CSV; never re-download in every run.

### Stage 4. Optimisation (weeks 3 to 5). **Starter script supplied**
Maximise Σ p_t (d_t − c_t) Δt subject to the Stage 2 constraints. Every term is linear in the variables, so this is a **linear programme (LP)**: the feasible region is a convex polytope and the optimum is at a vertex, so the solver's answer is the *global* best, not a local one. That guarantee is why LP is worth learning.

Then extend it, in this order:
1. **Your baseline** (`naive_schedule` in the script). You need something to beat.
2. **Degradation cost:** add a cost of £k per MWh discharged. The sample day currently cycles twice; find the k at which it stops doing the second cycle.
3. **Perfect foresight is cheating.** The LP sees tomorrow's prices before acting. That is fine for *day-ahead* trading (prices are known when you commit), but say clearly what you assume.
4. **Run it over every day of a year** and add up profit.

### Stage 5. Uncertainty and forecasting (weeks 6 to 8)
- **Regression forecast** of tomorrow's prices from today's prices, day of week, hour, and (optionally) wind and gas price. Compare: forecast-then-optimise profit versus perfect-foresight profit. The gap is the *value of information*.
- **Monte Carlo:** fit a distribution to the daily price *spread* (or simulate whole price paths with residual bootstrapping) and simulate thousands of years of revenue. Report a distribution, not one number.
- **Stochastic optimisation (stretch):** optimise expected profit over several price scenarios at once. Only attempt this once the above works.

### Stage 6. Financial analysis (weeks 9 to 10)
- **Net present value:** NPV = −Capex + Σ_{y=1}^{N} (Revenue_y − Opex_y) / (1 + r)^y
- **IRR:** the r that makes NPV = 0 (solve numerically, e.g. `scipy.optimize.brentq`).
- **Payback period** and a **degradation** effect on revenue: capacity fading by a few % a year. **[guess, about 2 % per year; find a source]**
- Capex for a GB 2-hour battery: find a current figure in £/kW or £/kWh from a published report. **[do not trust any number I would give; costs fell sharply in 2023 to 2025]**

### Stage 7. Evaluation: answer the research question (weeks 11 to 12)
- **Sensitivity analysis:** NPV against capex, round-trip efficiency, duration (1 h, 2 h, 4 h) and price volatility.
- **GB versus Spain:** the solar "duck curve" in Spain gives a reliable midday trough. Does that beat GB's wind-driven volatility?
- State the threshold result, e.g. "NPV turns positive once the average daily spread exceeds £X/MWh at capex £Y/kWh".

### Stage 8. Presentation (weeks 13 to 14)
- Public GitHub repository with a clear README, results charts and instructions to reproduce.
- A 6 to 10 page write-up in the structure of a short paper: question, method, results, limitations.
- Optional: a Streamlit dashboard where you slide the battery parameters and see the schedule and NPV change.

### Stage 9. Revenue stacking and a realistic Spain
- Add GB Dynamic Containment (NESO clearing prices). Each half-hour the LP splits power between arbitrage and reserved availability, keeping enough state of charge to deliver it, and stays linear.
- **Write the state-of-charge headroom rows yourself** (`reserve_headroom` in `src/battery_lp.py`): for reserved power r and delivery time τ, `r_low τ / η_d ≤ s` and `s + η_c r_high τ ≤ E` at both ends of every period.
- Re-run the 2025 GB backtest and investment case with stacking: revenue by source, NPV, IRR, break-even capex.
- Run Spain on a forecast fitted to Spanish prices, not perfect foresight.
- Sensitivity: NPV if DC prices fall 25 % and 50 %.
- Conclude honestly: is it investable, where, and under which assumptions.

---

## Free sources of historical day-ahead prices

| Market | Source | What you get | Access |
|---|---|---|---|
| GB | **Elexon Insights API** (developer.data.elexon.co.uk), dataset *Market Index Data (MID)* | Half-hourly market index price (from the N2EX/EPEX short-term markets) | Free, no key needed **[guess: no key, check on first call]** |
| GB | **Ember**, European Wholesale Electricity Price Data | Hourly/daily wholesale prices by country as CSV | Free download **[guess: check GB is still included]** |
| Spain | **OMIE** (omie.es), "marginalpdbc" daily files | Official day-ahead marginal price, Spain and Portugal | Free download; Python package `OMIEData` reads them |
| Spain | **ENTSO-E Transparency Platform** | Day-ahead prices for most of Europe | Free; register and request an API token; `entsoe-py` package |
| Spain | **ESIOS (Red Eléctrica)** | Prices plus demand, wind and solar output | Free API token on request by email |

Note: true GB day-ahead auction prices (N2EX / EPEX) are **paid** data. The Elexon market index is the standard free substitute; mention this in your write-up. ENTSO-E stopped publishing GB data after Brexit.

---

## Python tools

| Need | Tool |
|---|---|
| Data handling | `pandas` |
| Linear programming | `scipy.optimize.linprog` (used in the starter). Later, `PuLP` or `cvxpy` let you write constraints as equations rather than matrices |
| Regression | `statsmodels` (shows standard errors and p-values, better for a write-up than `scikit-learn`) |
| Monte Carlo | `numpy.random` |
| Charts | `matplotlib` |
| Dashboard | `streamlit` |
| Version control | `git` and GitHub |

---

## How this reads on a CV

> *Battery storage arbitrage model (Python).* Built a linear-programming model of a grid-scale battery trading GB and Spanish day-ahead electricity markets, using 3 years of historical prices. Compared optimal and rule-based strategies, quantified the cost of price uncertainty with Monte Carlo simulation, and evaluated investment returns (NPV, IRR) under varying capex and market volatility.

Fill in your actual numbers when you have them: a figure like "LP captured 34 % more revenue than a rule-based strategy" is what makes it credible.
