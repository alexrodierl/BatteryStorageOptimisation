import sys
from pathlib import Path

# Let tests import modules from src/ (e.g. `from data import clean_prices`).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
