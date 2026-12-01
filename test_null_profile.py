"""Offline checks for null-count comparison, pin integrity, and the OS gate."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import network_gate
import null_profile
import polars as pl
import provenance

BUILD = Path(__file__).resolve().parent
MAIN_JSON = null_profile.MAIN_JSON
EMPTY_JSON = (
    '{"columns":[{"name":"a","before":0,"after":0,"delta":0},'
    '{"name":"b","before":0,"after":0,"delta":0}]}'
)


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(BUILD / "null_profile.py"), *args],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=BUILD,
        check=False,
    )


def test_inherited_network_denial() -> None:
    network_gate.canaries()


def test_home_and_temp_are_inside_build() -> None:
    home = Path(os.environ["HOME"]).resolve()
    tmp = Path(os.environ["TMPDIR"]).resolve()
    root = BUILD.resolve()
    assert home.is_relative_to(root / ".local")
    assert tmp.is_relative_to(root / ".local")


def test_distribution_pin_and_record() -> None:
    checked = provenance.verify_installed()
    assert checked["version"] == "2.1.0"
    assert checked["sha"] == provenance.PINNED_SHA
    assert int(checked["polars"]) > 0
    assert int(checked["polars-runtime-32"]) > 0


def test_main_fixture_exact_json() -> None:
    before, after = null_profile.main_frames()
    assert dict(before.schema) == {"a": pl.Int64, "b": pl.Int64}
    assert dict(after.schema) == {"a": pl.Int64, "b": pl.Int64}
    payload = null_profile.compare_null_profiles(before, after)
    assert null_profile.dumps(payload) == MAIN_JSON
    completed = _cli()
    assert completed.returncode == 0
    assert completed.stdout == MAIN_JSON + "\n"
    assert completed.stderr == ""


def test_empty_typed_frames_are_zero() -> None:
    before, after = null_profile.empty_frames()
    assert before.height == 0 and after.height == 0
    assert dict(before.schema) == {"a": pl.Int64, "b": pl.Int64}
    assert dict(after.schema) == dict(before.schema)
    assert null_profile.dumps(null_profile.compare_null_profiles(before, after)) == EMPTY_JSON
    completed = _cli("empty")
    assert completed.returncode == 0
    assert completed.stdout == EMPTY_JSON + "\n"


def test_reordered_columns_match_main_json() -> None:
    before, after = null_profile.reordered_frames()
    assert list(before.columns) == ["b", "a"]
    rendered = null_profile.dumps(null_profile.compare_null_profiles(before, after))
    assert rendered == MAIN_JSON
    completed = _cli("reorder")
    assert completed.returncode == 0
    assert completed.stdout == MAIN_JSON + "\n"


def test_dtype_and_name_mismatches_are_redacted() -> None:
    dtype = _cli("mismatch-dtype")
    names = _cli("mismatch-names")
    assert dtype.returncode == 2 and names.returncode == 2
    assert dtype.stdout == null_profile.SCHEMA_MISMATCH + "\n"
    assert names.stdout == null_profile.SCHEMA_MISMATCH + "\n"
    assert "secretcol" not in names.stdout
    assert dtype.stderr == "" and names.stderr == ""


def test_invalid_names_and_width() -> None:
    completed = _cli("invalid-name")
    assert completed.returncode == 2
    assert completed.stdout == null_profile.INVALID_NAME + "\n"
    assert "bad-name" not in completed.stdout
    wide = {f"c{index:02d}": pl.Int64 for index in range(33)}
    frame = pl.DataFrame(schema=wide)
    try:
        null_profile.null_counts(frame)
    except null_profile.ProfileError as exc:
        assert exc.code == "INVALID_SCHEMA"
    else:
        raise AssertionError("wide schema accepted")
    long_name = "a" * 33
    renamed = pl.DataFrame({long_name: [None]}, schema={long_name: pl.Int64})
    try:
        null_profile.null_counts(renamed)
    except null_profile.ProfileError as exc:
        assert exc.code == "INVALID_NAME"
    else:
        raise AssertionError("long name accepted")


def test_nan_is_not_null() -> None:
    frame = null_profile.nan_frame()
    assert frame.schema["value"] == pl.Float64
    assert null_profile.null_counts(frame) == {"value": 1}
    completed = _cli("nan")
    assert completed.returncode == 0
    assert completed.stdout == '{"null_count":1}\n'
    assert "nan" not in completed.stdout.lower()


def test_one_empty_and_one_populated_frame() -> None:
    populated, _after = null_profile.main_frames()
    empty = pl.DataFrame(schema={"a": pl.Int64, "b": pl.Int64})
    payload = null_profile.compare_null_profiles(empty, populated)
    assert payload["columns"] == [
        {"name": "a", "before": 0, "after": 1, "delta": 1},
        {"name": "b", "before": 0, "after": 2, "delta": 2},
    ]


def test_exceptions_omit_values_and_tracebacks(capsys) -> None:
    def explode(_before: pl.DataFrame, _after: pl.DataFrame) -> dict:
        raise RuntimeError("raw value SECRET123")

    original = null_profile.compare_null_profiles
    null_profile.compare_null_profiles = explode
    try:
        code = null_profile.main([])
    finally:
        null_profile.compare_null_profiles = original
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert code == 2
    assert captured.out == null_profile.CHECKER_ERROR + "\n"
    assert captured.err == ""
    assert "SECRET123" not in captured.out


def test_direct_schema_mismatch_has_no_payload() -> None:
    before = pl.DataFrame({"a": [1], "b": [None]}, schema={"a": pl.Int64, "b": pl.Int64})
    after = pl.DataFrame({"a": [1], "c": [None]}, schema={"a": pl.Int64, "c": pl.Utf8})
    try:
        null_profile.compare_null_profiles(before, after)
    except null_profile.ProfileError as exc:
        assert exc.code == "SCHEMA_MISMATCH"
        assert "Utf8" not in exc.code
    else:
        raise AssertionError("mismatch accepted")


def test_output_is_sorted_and_compact() -> None:
    text = null_profile.dumps(
        null_profile.compare_null_profiles(*null_profile.main_frames())
    )
    parsed = json.loads(text)
    assert [column["name"] for column in parsed["columns"]] == ["a", "b"]
    assert " " not in text
    assert text == MAIN_JSON
