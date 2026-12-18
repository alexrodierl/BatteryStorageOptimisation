"""
Every chart the project draws, and where results are written.

Each plot_* function draws one chart on a matplotlib Figure (no pyplot, so no global
state and no window) and saves it with _save(): one place for the folder, the
resolution and the message. The functions take results already computed by the
model modules and import none of them, so any module can draw without an import cycle.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from battery import DEFAULT_BATTERY
from data import GB_TZ, REPO_ROOT

RESULTS = REPO_ROOT / "results"    # charts and CSV results
DPI = 150                          # dots per inch of every saved chart


def _save(fig: Figure, path: Path) -> None:
    """Write a finished chart to `path` (folders created) at DPI."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI)
    print(f"Chart saved to {path}")


def _month_labels(months) -> list[str]:
    return [pd.Timestamp(2000, m, 1).strftime("%b") for m in months]


# ---------------------------------------------------------------------------
# One day (battery_lp.py, the dashboard)
# ---------------------------------------------------------------------------
def schedule_figure(prices: np.ndarray, c: np.ndarray, d: np.ndarray, s: np.ndarray, dt: float,
                    title: str, soc_start: float = DEFAULT_BATTERY.soc_0,
                    reserve: tuple[np.ndarray, np.ndarray] | None = None,
                    band: tuple[np.ndarray, np.ndarray] | None = None,
                    start_label: str = "local midnight") -> Figure:
    """
    Prices, net discharge and state of charge for one day (a matplotlib Figure).

    For a stacked day, `reserve` = (r_low, r_high) in MW is drawn as DC Low above zero
    and DC High below it, and `band` = (floor, ceiling) in MWh (optimiser.headroom_band)
    as the range of charge the reserve allows; the state of charge must stay inside it.
    """
    hrs = np.arange(len(prices)) * dt
    edges = np.arange(len(prices) + 1) * dt
    fig = Figure(figsize=(9, 4))
    ax1 = fig.subplots()
    ax1.stairs(prices, edges, baseline=None, color="black", label="price")
    ax1.set_xlabel(f"hours elapsed since {start_label}"); ax1.set_ylabel("price per MWh")
    ax2 = ax1.twinx()
    ax2.bar(hrs, d - c, width=dt, align="edge", alpha=0.4, label="net discharge (MW)")
    if band is not None:
        floor, ceiling = band
        ax2.stairs(ceiling, edges, baseline=floor, fill=True, color="tab:green", alpha=0.12,
                   label="charge the reserve allows (MWh)")
    if reserve is not None:
        r_low, r_high = reserve
        ax2.stairs(r_low, edges, color="tab:purple", lw=1, label="DC Low reserved (MW)")
        ax2.stairs(-np.asarray(r_high), edges, color="tab:orange", lw=1, label="DC High reserved (MW, below 0)")
    ax2.plot(edges, np.concatenate([[soc_start], s]), color="tab:green", label="state of charge (MWh)")
    ax2.set_ylabel("MW  /  MWh")
    ax1.set_title(title, fontsize=10)
    fig.legend(loc="upper center", ncol=3, frameon=False, fontsize=None if reserve is None else 8)
    fig.tight_layout(rect=(0, 0, 1, 0.9 if reserve is None else 0.85))
    return fig


def plot_schedule(prices: np.ndarray, c: np.ndarray, d: np.ndarray, s: np.ndarray,
                  dt: float, title: str, path: Path) -> None:
    """Save `schedule_figure` for the reference battery to `path`."""
    _save(schedule_figure(prices, c, d, s, dt, title), path)


# ---------------------------------------------------------------------------
# A year of trading (backtest.py)
# ---------------------------------------------------------------------------
def plot_monthly(daily: pd.DataFrame, title: str, path: Path) -> None:
    """Bar chart of LP and naive profit by month."""
    monthly = daily[["lp_profit", "naive_profit"]].groupby(daily.index.month).sum() / 1e3
    x = np.arange(len(monthly))
    fig = Figure(figsize=(9, 4))
    ax = fig.subplots()
    ax.bar(x - 0.2, monthly["lp_profit"], width=0.4, label="LP (perfect foresight within each day)")
    ax.bar(x + 0.2, monthly["naive_profit"], width=0.4, label="naive rule")
    ax.set_xticks(x, _month_labels(monthly.index))
    ax.set_ylabel("profit (GBP thousand)")
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    fig.tight_layout()
    _save(fig, path)


def plot_degradation_sweep(totals: pd.DataFrame, title: str, path: Path) -> None:
    """LP and naive annual profit against the wear charge."""
    fig = Figure(figsize=(7, 4))
    ax = fig.subplots()
    ax.plot(totals.index, totals["lp"] / 1e3, marker="o", label="LP")
    ax.plot(totals.index, totals["naive"] / 1e3, marker="o", label="naive rule")
    ax.set_xticks(totals.index)
    ax.set_xlabel("degradation cost (GBP per MWh discharged)")
    ax.set_ylabel("annual profit (GBP thousand)")
    ax.set_ylim(bottom=0)
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False)
    fig.tight_layout()
    _save(fig, path)


# ---------------------------------------------------------------------------
# Forecasts and uncertainty (forecast.py, uncertainty.py, finance.py)
# ---------------------------------------------------------------------------
def plot_week(actual: pd.Series, forecasts: dict[str, pd.Series], title: str, path: Path,
              tz: str = GB_TZ) -> None:
    """One week of actual prices against the forecasts, in local time."""
    fig = Figure(figsize=(10, 4))
    ax = fig.subplots()
    local = actual.index.tz_convert(tz)
    ax.plot(local, actual, color="black", lw=1.5, label="actual")
    for name, f in forecasts.items():
        ax.plot(local, f.reindex(actual.index), lw=1, label=name)
    ax.set_ylabel("price (GBP/MWh)")
    ax.set_title(title, fontsize=10)
    ax.legend(frameon=False, ncol=3)
    fig.autofmt_xdate()
    fig.tight_layout()
    _save(fig, path)


def plot_profit_histogram(profits: np.ndarray, actual: float, perfect: float, title: str,
                          path: Path, year: int, percentiles: tuple[float, float]) -> None:
    """Histogram of simulated annual profit, with the actual and perfect-foresight values."""
    lo, hi = np.percentile(profits, percentiles)
    fig = Figure(figsize=(8, 4))
    ax = fig.subplots()
    ax.hist(profits / 1e6, bins=40, color="tab:blue", alpha=0.7)
    ax.axvline(profits.mean() / 1e6, color="black", label=f"mean {profits.mean() / 1e6:.3f}m")
    for v in (lo, hi):
        ax.axvline(v / 1e6, color="black", ls="--", lw=1)
    ax.axvline(actual / 1e6, color="tab:red", label=f"actual {year} {actual / 1e6:.3f}m")
    ax.axvline(perfect / 1e6, color="tab:green", label=f"perfect foresight {perfect / 1e6:.3f}m")
    ax.set_xlabel("annual profit after degradation (GBP million)")
    ax.set_ylabel("simulated years")
    ax.set_title(title + f"; dashed: {percentiles[0]}th and {percentiles[1]}th percentiles",
                 fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    _save(fig, path)


def plot_npv_histogram(npvs: dict[str, np.ndarray], title: str, path: Path) -> None:
    """Overlaid NPV histograms, one per view of revenue risk, with NPV = 0 marked."""
    fig = Figure(figsize=(8, 4))
    ax = fig.subplots()
    for name, values in npvs.items():
        ax.hist(values / 1e6, bins=60, alpha=0.6,
                label=f"{name}: P(NPV > 0) = {np.mean(values > 0):.1%}")
    ax.axvline(0.0, color="black", lw=1)
    ax.set_xlabel("NPV (GBP million, real)")
    ax.set_ylabel("revenue paths")
    ax.set_title(title, fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    _save(fig, path)


# ---------------------------------------------------------------------------
# Investment case (sensitivity.py, markets.py, stacking.py)
# ---------------------------------------------------------------------------
def plot_tornado(table: pd.DataFrame, base: float, title: str, path: Path) -> None:
    """Horizontal bars from the base NPV to the low- and high-input NPVs."""
    rows = table.iloc[::-1]                                   # largest swing at the top
    y = np.arange(len(rows))
    fig = Figure(figsize=(9, 4.5))
    ax = fig.subplots()
    for i, (_, r) in enumerate(rows.iterrows()):
        for value, label, colour in ((r["npv_low"], r["low"], "tab:blue"),
                                     (r["npv_high"], r["high"], "tab:orange")):
            ax.barh(i, (value - base) / 1e6, left=base / 1e6, color=colour, alpha=0.8)
            ax.text(value / 1e6, i, f" {label} ", va="center", fontsize=7,
                    ha="left" if value >= base else "right")
    ax.axvline(base / 1e6, color="black", lw=1)
    ax.axvline(0.0, color="grey", lw=1, ls="--")
    ax.set_yticks(y, rows["input"])
    ax.set_xlabel("NPV (GBP million, real). Blue: low input, orange: high input; "
                  "black: base case; dashed: NPV = 0")
    ax.set_title(title, fontsize=9)
    fig.tight_layout()
    _save(fig, path)


def plot_break_even(curve: pd.DataFrame, base_capex: float, title: str, path: Path, year: int) -> None:
    """Break-even capex against the average daily spread, one line per strategy."""
    fig = Figure(figsize=(8, 4))
    ax = fig.subplots()
    for strategy in curve["strategy"].unique():
        part = curve[curve["strategy"] == strategy]
        ax.plot(part["average_daily_spread"], part["break_even_capex"], marker="o", label=strategy)
    ax.axhline(base_capex, color="black", ls="--", lw=1, label=f"base capex {base_capex:.0f} GBP/kW")
    ax.axvline(curve["average_daily_spread"][curve["volatility"] == 1.0].iloc[0], color="grey",
               lw=1, label=f"GB {year} average spread")
    ax.set_xlabel("average daily spread, max - min (GBP/MWh)")
    ax.set_ylabel("break-even capex (GBP/kW)")
    ax.set_title(title, fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    _save(fig, path)


def plot_markets(results: dict[str, dict], shapes: dict[str, pd.Series], path: Path, year: int) -> None:
    """Average daily price shape and monthly LP profit for each market."""
    fig = Figure(figsize=(11, 4))
    left, right = fig.subplots(1, 2)
    for name, shape in shapes.items():
        left.plot(shape.index, shape.values, marker=".", label=name)
    left.set_xlabel("local hour of day")
    left.set_ylabel("average price (GBP/MWh)")
    left.set_title(f"Average daily price shape, {year}", fontsize=9)
    left.legend(frameon=False)
    x = np.arange(12)
    for i, (name, r) in enumerate(results.items()):
        monthly = r["monthly"].reindex(range(1, 13), fill_value=0.0)
        right.bar(x + (i - 0.5) * 0.4, monthly / 1e3, width=0.4, label=name)
    right.set_xticks(x, _month_labels(range(1, 13)))
    right.set_ylabel("LP profit (GBP thousand)")
    right.set_title(f"Monthly LP profit, 50 MW / 100 MWh, {year}", fontsize=9)
    right.legend(frameon=False)
    fig.tight_layout()
    _save(fig, path)


def plot_revenue(table: pd.DataFrame, title: str, path: Path) -> None:
    """Annual revenue by source for each case, with NPV written above each bar."""
    rows = table.reset_index(drop=True)
    names = [f"{r['strategy']}\n{r['case']}" + ("" if r["dc_price_factor"] == 0 else
                                                f"\nDC x{r['dc_price_factor']:.2f}")
             for _, r in rows.iterrows()]
    x = np.arange(len(rows))
    fig = Figure(figsize=(12, 4.8))
    ax = fig.subplots()
    ax.bar(x, rows["arbitrage_revenue"] / 1e6, label="day-ahead arbitrage")
    ax.bar(x, rows["dc_revenue"] / 1e6, bottom=rows["arbitrage_revenue"] / 1e6,
           label="Dynamic Containment availability")
    for i, r in rows.iterrows():
        ax.text(i, r["net_revenue"] / 1e6, f"NPV {r['npv'] / 1e6:+.1f}m", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x, names, fontsize=6)
    ax.set_ylabel("annual revenue (GBP million, real)")
    ax.set_title(title, fontsize=9)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    _save(fig, path)
