"""Tests for src/rebuild.py (the full rebuild itself is checked by running it)."""

import pytest

import rebuild


def test_every_step_is_a_script_in_src():
    for script, *_ in rebuild.STEPS:
        assert (rebuild.SRC / script).is_file(), script


def test_clear_results_removes_files_only(tmp_path):
    (tmp_path / "a.png").write_bytes(b"x")
    (tmp_path / "b.csv").write_text("x")
    (tmp_path / "keep").mkdir()
    assert rebuild.clear_results(tmp_path) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["keep"]
    assert rebuild.clear_results(tmp_path / "absent") == 0


def test_a_failing_step_stops_the_rebuild():
    with pytest.raises(RuntimeError, match="no_such_script.py failed"):
        rebuild.run((("no_such_script.py",),))
