"""Tests for src/config.py: the single source of model assumptions."""

import pytest

from config import ENTRY_KEYS, STATUSES, load_config, load_section

ENTRY = 'unit = "u"\nstatus = "guess"\nsource = "s"\n'


def test_every_entry_in_the_real_config_is_documented():
    config = load_config()
    assert {"battery", "dispatch", "finance", "markets"} <= set(config)
    for entries in config.values():
        for entry in entries.values():
            assert ENTRY_KEYS <= set(entry) and entry["status"] in STATUSES


def test_load_section_returns_values_in_the_order_asked(tmp_path):
    path = tmp_path / "a.toml"
    path.write_text(f"[s.b]\nvalue = 2.0\n{ENTRY}[s.a]\nvalue = 1.0\n{ENTRY}")
    assert list(load_section("s", ["a", "b"], path).items()) == [("a", 1.0), ("b", 2.0)]


def test_missing_entry_or_section_is_refused(tmp_path):
    path = tmp_path / "a.toml"
    path.write_text(f"[s.a]\nvalue = 1.0\n{ENTRY}")
    with pytest.raises(ValueError, match=r"lacks s entries: \['b'\]"):
        load_section("s", ["a", "b"], path)
    with pytest.raises(ValueError, match="lacks other entries"):
        load_section("other", ["a"], path)


@pytest.mark.parametrize("body, message", [
    ('value = 1.0\nunit = "u"\nstatus = "guess"\n', "needs"),            # no source
    ('value = 1.0\nunit = "u"\nstatus = "maybe"\nsource = "s"\n', "status"),
])
def test_undocumented_entry_is_refused(tmp_path, body, message):
    path = tmp_path / "a.toml"
    path.write_text(f"[s.a]\n{body}")
    with pytest.raises(ValueError, match=message):
        load_config(path)
