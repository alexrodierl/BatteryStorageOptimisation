"""
Backtest a year: the LP and the naive rule on every GB day, carrying state of charge.

Run:  python src/backtest.py          (2025)
      python src/backtest.py 2024     (any year; the year before is also needed, to fit
                                       the forecast that values charge left at midnight)

Writes results/backtest_<year>.csv (daily results at DEGRADATION_COST) and two charts:
monthly profit, and annual profit against the degradation cost. Also prints annual
LP profit under three values of charge left at midnight (end_of_day_comparison()).

Design notes
------------
* Each day is optimised knowing only that day's prices (day-ahead: tomorrow's
  auction has not cleared when today's schedule is committed).
* The day starts with the charge the previous day left and may end anywhere
  (soc_end=None), so energy bought late one day can be sold the next morning.
  Summing daily profits is then exact cash accounting.
* The year starts empty (SOC_START = 0), so every MWh sold was bought within the
  year. Charge left at the end of the year is not valued (at most one battery's energy).
* A day with missing prices is skipped: the battery idles, its charge is carried
  unchanged, and the day is flagged in the CSV and the printed summary.
* Charge left at midnight can be given a value (GBP per MWh in store) so the LP
  does not dump it before midnight. The value must be known when the day is
  planned, so it comes from a forecast of the next day, never its real prices:
  see next_day_value(). Profits are always cash at the real prices. In 2024 and
  2025 a forecast value lowers annual profit (end_of_day_comparison()), so the
  main results give charge at midnight no value.
* The LP can plan on a forecast instead of the real prices (plan_prices) and is
  then settled at the real prices; uncertainty.py uses this.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from battery import DEFAULT_BATTERY, Battery
from battery_lp import (DEGRADATION_COST, DT_GB, RESULTS, SIMULTANEOUS_TOL, Reserve, naive_schedule,
                        optimise, optimise_stacked, schedule_profit, stored_energy_value)
from data import GB_TZ, by_day, fetch_prices
from forecast import TEST_YEAR, PriceRegression, year
from price_summary import profitable_days

SOC_START = 0.0                            # MWh at 00:00 on 1 January
DEG_COST_SWEEP = (0.0, 5.0, 10.0, 20.0)    # GBP per MWh discharged


def schedule_year(prices: pd.Series, strategy: str = "lp", deg_cost: float = DEGRADATION_COST,
                  dt: float = DT_GB, soc_start: float = SOC_START,
                  plan_prices: pd.Series | None = None,
                  stored_value: pd.Series | None = None,
                  battery: Battery = DEFAULT_BATTERY, tz: str = GB_TZ,
                  reserve_plan: pd.DataFrame | None = None, headroom: bool = True) -> pd.DataFrame:
    """
    Run one strategy day by day over every local day (time zone `tz`) in `prices`,
    carrying charge.

    strategy "lp":    optimise() on that day's plan_prices (default: the real prices,
                      i.e. perfect foresight within the day), end of day free, with
                      charge left at midnight worth stored_value[date] GBP per MWh
                      (default 0).
    strategy "naive": naive_schedule() on the real prices.

    reserve_plan stacks frequency response on the LP: the availability prices it plans
    on (columns "low" and "high" in GBP per MW per hour, "block" the contract block),
    on the same UTC grid as `prices`. optimise_stacked() then plans each EFA day
    (23:00 to 23:00 local), so every 4-hour EFA block lies within one LP and holds one
    reserve level; `prices` should then cover whole EFA days. A missing reserve price
    plans as 0 (no reserve offered). headroom=False drops the state-of-charge headroom
    rows (a relaxation; see Reserve).

    A day is idle (no trades, charge kept) if its real prices or its plan are
    incomplete. Returns one row per period, UTC index, with columns
    date, charge_mw, discharge_mw, soc_mwh, reserve_low_mw, reserve_high_mw, idle.
    """
    if strategy not in ("lp", "naive"):
        raise ValueError(f"unknown strategy {strategy!r}")
    if reserve_plan is not None and strategy != "lp":
        raise ValueError("only the LP can stack frequency response")
    frames = []
    soc = soc_start
    for date, day in by_day(prices, tz, efa=reserve_plan is not None):
        p = day.to_numpy(dtype=float)
        plan = plan_prices.reindex(day.index).to_numpy(dtype=float) if plan_prices is not None else p
        r_low = r_high = np.zeros(len(p))
        if np.isnan(p).any() or np.isnan(plan).any():
            c = d = np.zeros(len(p))
            s = np.full(len(p), soc)
        elif reserve_plan is not None:
            value = 0.0 if stored_value is None else float(stored_value.get(date, 0.0))
            offer = reserve_plan.reindex(day.index.tz_convert("UTC"))
            reserve = Reserve(offer["low"].fillna(0.0).to_numpy(), offer["high"].fillna(0.0).to_numpy(),
                              offer["block"].to_numpy(), headroom=headroom)
            c, d, s, r_low, r_high, _ = optimise_stacked(plan, reserve, dt, deg_cost, soc_start=soc,
                                                         soc_end=None, terminal_value=value,
                                                         battery=battery)
        elif strategy == "lp":
            value = 0.0 if stored_value is None else float(stored_value.get(date, 0.0))
            c, d, s, _ = optimise(plan, dt, deg_cost, soc_start=soc, soc_end=None,
                                  terminal_value=value, battery=battery)
        else:
            c, d, s, _ = naive_schedule(p, dt, deg_cost, soc_start=soc, battery=battery)
        soc = s[-1]
        frames.append(pd.DataFrame({"date": date, "charge_mw": c, "discharge_mw": d, "soc_mwh": s,
                                    "reserve_low_mw": r_low, "reserve_high_mw": r_high,
                                    "idle": np.isnan(p).any() or np.isnan(plan).any()},
                                   index=day.index.tz_convert("UTC")))
    return pd.concat(frames)


def daily_summary(prices: pd.Series, schedule: pd.DataFrame, deg_cost: float = DEGRADATION_COST,
                  dt: float = DT_GB) -> pd.DataFrame:
    """
    Settle a schedule at the real prices, one row per GB day:
        profit (GBP, after degradation), discharged_mwh, soc_end, idle,
        simultaneous_periods (periods with charge and discharge both above SIMULTANEOUS_TOL)
    """
    rows = []
    for date, day in schedule.groupby("date"):
        c, d = day["charge_mw"].to_numpy(), day["discharge_mw"].to_numpy()
        p = prices.reindex(day.index).fillna(0.0).to_numpy()     # idle days trade nothing
        rows.append({"date": date, "profit": schedule_profit(p, c, d, dt, deg_cost),
                     "discharged_mwh": float(d.sum() * dt), "soc_end": day["soc_mwh"].iloc[-1],
                     "idle": bool(day["idle"].iloc[0]),
                     "simultaneous_periods": int(np.sum(np.minimum(c, d) > SIMULTANEOUS_TOL))})
    out = pd.DataFrame(rows)
    out["date"] = pd.to_datetime(out["date"])
    return out.set_index("date")


def run_backtest(prices: pd.Series, deg_cost: float = DEGRADATION_COST, dt: float = DT_GB,
                 soc_start: float = SOC_START,
                 stored_value: pd.Series | None = None,
                 battery: Battery = DEFAULT_BATTERY, tz: str = GB_TZ) -> pd.DataFrame:
    """
    The LP (perfect foresight within each day) and the naive rule over every GB day.
    One row per day, indexed by date:
        periods, missing_periods
        lp_profit, naive_profit                     GBP, after degradation
        lp_discharged_mwh, naive_discharged_mwh     energy sold to the grid
        lp_soc_end, naive_soc_end                   MWh carried into the next day
        lp_simultaneous_periods                     periods with c > 0 and d > 0 at once
    stored_value (GBP per MWh, by date) values the LP's charge at midnight; None is 0.
    """
    counts = by_day(prices, tz).agg(periods="size", missing_periods=lambda d: int(d.isna().sum()))
    counts.index = pd.to_datetime(counts.index)
    out = [counts]
    for name in ("lp", "naive"):
        schedule = schedule_year(prices, name, deg_cost, dt, soc_start,
                                 stored_value=stored_value if name == "lp" else None,
                                 battery=battery, tz=tz)
        daily = daily_summary(prices, schedule, deg_cost, dt)
        keep = ["profit", "discharged_mwh", "soc_end"] + (["simultaneous_periods"] if name == "lp" else [])
        out.append(daily[keep].add_prefix(f"{name}_"))
    result = pd.concat(out, axis=1)
    result.index.name = "date"
    return result[[c for c in result.columns if c != "lp_simultaneous_periods"]
                  + ["lp_simultaneous_periods"]]


def next_day_value(next_day_prices: pd.Series, deg_cost: float = DEGRADATION_COST,
                   dt: float = DT_GB, method: str = "shadow",
                   battery: Battery = DEFAULT_BATTERY) -> pd.Series:
    """
    Value of charge left at midnight on each day D (GBP per MWh in store), from the
    prices of D+1. Indexed by D; days with incomplete prices are left out (value 0
    in schedule_year()).

    method "shadow": the marginal value of charge at the start of D+1,
                     stored_energy_value() at mid-range charge (the LP's dual).
    method "mean":   eta_d * (mean price of D+1 - deg_cost): each MWh in store sells
                     eta_d MWh at the average price, less wear. Simple, but it ignores
                     that the next day can also buy cheaply, so it overvalues storage.

    To be usable when D is planned, next_day_prices must be known on D-1: a
    two-day-ahead forecast. Passing the real prices gives an upper bound, not a
    strategy.
    """
    if method not in ("shadow", "mean"):
        raise ValueError(f"unknown method {method!r}")
    values = {}
    for date, day in by_day(next_day_prices):
        p = day.to_numpy(dtype=float)
        if np.isnan(p).any():
            continue
        values[date - pd.Timedelta(days=1)] = (
            stored_energy_value(p, dt, deg_cost, battery=battery) if method == "shadow"
            else battery.eta_d * (p.mean() - deg_cost))
    return pd.Series(values, name="stored_value", dtype=float)


def uplift_pct(lp: float, naive: float) -> float:
    """How much more the LP earns than the rule, as a percentage of the rule's profit."""
    return 100.0 * (lp - naive) / naive


def equivalent_cycles(discharged_mwh: float, battery: Battery = DEFAULT_BATTERY) -> float:
    """Full cycles: energy drawn from the store (discharged / eta_d) over its capacity."""
    return discharged_mwh / battery.eta_d / battery.energy_mwh


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def plot_monthly(daily: pd.DataFrame, title: str, path: Path) -> None:
    """Bar chart of LP and naive profit by month."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    monthly = daily[["lp_profit", "naive_profit"]].groupby(daily.index.month).sum() / 1e3
    x = np.arange(len(monthly))
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar(x - 0.2, monthly["lp_profit"], width=0.4, label="LP (perfect foresight within each day)")
    ax.bar(x + 0.2, monthly["naive_profit"], width=0.4, label="naive rule")
    ax.set_xticks(x, [pd.Timestamp(2000, m, 1).strftime("%b") for m in monthly.index])
    ax.set_ylabel("profit (GBP thousand)")
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    _save(fig, path)


def plot_degradation_sweep(totals: pd.DataFrame, title: str, path: Path) -> None:
    """LP and naive annual profit against the wear charge."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(totals.index, totals["lp"] / 1e3, marker="o", label="LP")
    ax.plot(totals.index, totals["naive"] / 1e3, marker="o", label="naive rule")
    ax.set_xticks(totals.index)
    ax.set_xlabel("degradation cost (GBP per MWh discharged)")
    ax.set_ylabel("annual profit (GBP thousand)")
    ax.set_ylim(bottom=0)
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    _save(fig, path)


def _save(fig, path: Path) -> None:
    import matplotlib.pyplot as plt

    fig.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {path}")


# ---------------------------------------------------------------------------
def end_of_day_comparison(history: pd.Series, y: int) -> pd.DataFrame:
    """
    Annual LP profit in year y under four values of charge left at midnight:
    none, the mean price and the shadow price of a two-day-ahead forecast fitted on
    year y - 1, and the shadow price from the real next-day prices (an upper bound
    nobody can trade on).
    `history` must cover years y - 1 and y.
    """
    prices = year(history, y)
    forecast = PriceRegression.fit(year(history, y - 1), horizon=2).predict(history)
    rules = {"none (0)": None,
             "forecast mean price x eta_d": next_day_value(forecast, method="mean"),
             "forecast shadow price": next_day_value(forecast),
             "real next-day shadow price (bound)": next_day_value(prices)}
    naive = daily_summary(prices, schedule_year(prices, "naive"))["profit"].sum()
    rows = {}
    for name, value in rules.items():
        lp = daily_summary(prices, schedule_year(prices, "lp", stored_value=value))["profit"].sum()
        rows[name] = {"lp": lp, "naive": naive, "uplift_pct": uplift_pct(lp, naive),
                      "mean_value": np.nan if value is None else value.mean()}
    return pd.DataFrame(rows).T


def main() -> None:
    """Run the year backtest, the wear sweep and the midnight-value comparison; print and save."""
    y = int(sys.argv[1]) if len(sys.argv) > 1 else TEST_YEAR
    history = fetch_prices(f"{y - 1}-01-01", f"{y + 1}-01-01")
    prices = year(history, y)
    costs = sorted(set(DEG_COST_SWEEP) | {DEGRADATION_COST})
    runs = {k: run_backtest(prices, k) for k in costs}
    daily = runs[DEGRADATION_COST]

    csv_path = RESULTS / f"backtest_{y}.csv"
    daily.to_csv(csv_path, float_format="%.2f")
    print(f"\nDaily results saved to {csv_path}")

    lp, naive = daily["lp_profit"].sum(), daily["naive_profit"].sum()
    print(f"\nGB {y}, degradation {DEGRADATION_COST:.0f} GBP per MWh discharged")
    print(f"  LP annual profit     {lp:>12,.0f}   "
          f"({equivalent_cycles(daily['lp_discharged_mwh'].sum()):.0f} equivalent full cycles)")
    print(f"  naive annual profit  {naive:>12,.0f}   "
          f"({equivalent_cycles(daily['naive_discharged_mwh'].sum()):.0f} equivalent full cycles)")
    print(f"  LP uplift over naive {uplift_pct(lp, naive):>11.1f} %")

    skipped = daily.index[daily["missing_periods"] > 0]
    if len(skipped):
        print(f"  skipped (missing prices, battery idle): {', '.join(f'{d:%Y-%m-%d}' for d in skipped)}")
    simultaneous = daily.loc[daily["lp_simultaneous_periods"] > 0, "lp_simultaneous_periods"]
    print(f"  LP periods charging and discharging at once: {simultaneous.sum()}"
          + "".join(f"\n    {d:%Y-%m-%d}: {n}" for d, n in simultaneous.items()))

    totals = pd.DataFrame({k: {"lp": r["lp_profit"].sum(), "naive": r["naive_profit"].sum(),
                               "simultaneous": r["lp_simultaneous_periods"].sum()}
                           for k, r in runs.items()}).T
    print("\nAnnual profit against degradation cost")
    print(f"  {'cost':>5} {'LP':>12} {'naive':>12} {'uplift':>8} {'simult.':>8} {'profitable days':>16}")
    for k, t in totals.iterrows():
        print(f"  {k:>5.0f} {t['lp']:>12,.0f} {t['naive']:>12,.0f} "
              f"{uplift_pct(t['lp'], t['naive']):>7.1f}% {t['simultaneous']:>8.0f} "
              f"{profitable_days(prices, deg_cost=k):>12} of {by_day(prices).ngroups}")

    eod = end_of_day_comparison(history, y)
    print(f"\nValue of charge left at midnight (forecast fitted on {y - 1})")
    print(f"  {'rule':<36} {'mean value':>10} {'LP':>12} {'uplift':>8}")
    for name, r in eod.iterrows():
        mean = "" if np.isnan(r["mean_value"]) else f"{r['mean_value']:.1f}"
        print(f"  {name:<36} {mean:>10} {r['lp']:>12,.0f} {r['uplift_pct']:>7.1f}%")

    plot_monthly(daily, f"GB {y}: monthly profit, degradation {DEGRADATION_COST:.0f} GBP/MWh",
                 RESULTS / f"backtest_{y}_monthly.png")
    plot_degradation_sweep(totals, f"GB {y}: annual profit against degradation cost",
                           RESULTS / f"backtest_{y}_degradation.png")


if __name__ == "__main__":
    main()
