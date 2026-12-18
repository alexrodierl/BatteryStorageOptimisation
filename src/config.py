"""
The one reader for config/assumptions.toml, where every model assumption lives.

Each entry is a TOML table [section.name] with a value, a unit, a status ("sourced",
"derived" or "guess") and a source. Models read the values through `load_section`, so
the units and sources stay next to the numbers in one file.
"""

import tomllib
from collections.abc import Iterable
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "assumptions.toml"
ENTRY_KEYS = frozenset({"value", "unit", "status", "source"})
STATUSES = frozenset({"sourced", "derived", "guess"})


def load_config(path: Path = CONFIG_PATH) -> dict[str, dict[str, dict]]:
    """Every section of the config, entries in full; refuses an undocumented entry."""
    with open(path, "rb") as f:
        config = tomllib.load(f)
    for section, entries in config.items():
        for name, entry in entries.items():
            if not ENTRY_KEYS <= set(entry):
                raise ValueError(f"{path}: [{section}.{name}] needs {sorted(ENTRY_KEYS)}")
            if entry["status"] not in STATUSES:
                raise ValueError(f"{path}: [{section}.{name}] status {entry['status']!r} "
                                 f"is not one of {sorted(STATUSES)}")
    return config


def load_section(section: str, names: Iterable[str], path: Path = CONFIG_PATH) -> dict[str, float]:
    """The values of the named entries of one section; raises if any is missing."""
    entries = load_config(path).get(section, {})
    names = list(names)
    missing = sorted(set(names) - set(entries))
    if missing:
        raise ValueError(f"{path} lacks {section} entries: {missing}")
    return {name: entries[name]["value"] for name in names}
