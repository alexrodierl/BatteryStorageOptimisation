"""
Rebuild every result and chart in results/ from scratch.

Run:  python src/rebuild.py

Empties results/, then runs each script in the order its inputs need. Prices come from
the caches in data/ (downloaded on first use if missing), so the rebuild runs offline
and reproduces the committed results. Stops at the first script that fails.
"""

import subprocess
import sys
import time
from pathlib import Path

from battery_lp import RESULTS

SRC = Path(__file__).resolve().parent
STEPS = (                                  # script and its arguments, in run order
    ("battery_lp.py",),                    # built-in sample day
    ("battery_lp.py", "--sample-days"),    # five chosen 2025 days
    ("backtest.py",),                      # every 2025 day, LP against the baseline
    ("backtest.py", "2024"),               # the same for 2024
    ("forecast.py",),                      # forecast errors
    ("uncertainty.py",),                   # forecast-then-optimise and Monte Carlo
    ("finance.py",),                       # NPV, IRR, payback, LCOS, P(NPV > 0)
    ("sensitivity.py",),                   # tornado and break-evens
    ("markets.py",),                       # GB against Spain
    ("stacking.py",),                      # arbitrage plus Dynamic Containment
    ("robustness.py",),                    # 2024 against 2025, NPV at 2024 to 2025 price levels
    ("price_summary.py",),                 # price statistics (printed only)
)


def clear_results(results: Path = RESULTS) -> int:
    """Delete the files in results/ so nothing stale survives; returns how many."""
    files = [p for p in results.glob("*") if p.is_file()] if results.exists() else []
    for p in files:
        p.unlink()
    return len(files)


def run(steps: tuple[tuple[str, ...], ...] = STEPS) -> None:
    """Run each script in turn; raise on the first failure."""
    for script, *args in steps:
        label = " ".join([script, *args])
        print(f"--- {label}", flush=True)
        start = time.perf_counter()
        done = subprocess.run([sys.executable, str(SRC / script), *args], cwd=SRC.parent,
                              stdout=subprocess.DEVNULL)
        if done.returncode != 0:
            raise RuntimeError(f"{label} failed with exit code {done.returncode}")
        print(f"    done in {time.perf_counter() - start:.0f} s", flush=True)


def main() -> None:
    """Empty results/ and rebuild everything."""
    print(f"Removed {clear_results()} files from {RESULTS}")
    run()
    print(f"Rebuilt: {', '.join(sorted(p.name for p in RESULTS.glob('*')))}")


if __name__ == "__main__":
    main()
