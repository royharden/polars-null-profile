"""Sorted per-column null-count comparison for two in-memory frames.

NaN is distinct from null. An explicit Float64 column of ``[float("nan"), None]``
has a null count of 1 because only the missing value is null. This module does
not read files, join frames, or include row values in its output.
"""

from __future__ import annotations

import json
import re
import sys

import polars as pl

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}\Z")
MIN_COLUMNS = 1
MAX_COLUMNS = 32
MAIN_JSON = (
    '{"columns":[{"name":"a","before":1,"after":2,"delta":1},'
    '{"name":"b","before":2,"after":1,"delta":-1}]}'
)
SCHEMA_MISMATCH = '{"error":"SCHEMA_MISMATCH"}'
INVALID_NAME = '{"error":"INVALID_NAME"}'
INVALID_SCHEMA = '{"error":"INVALID_SCHEMA"}'
CHECKER_ERROR = '{"error":"CHECKER_ERROR"}'
_ERRORS = {
    "SCHEMA_MISMATCH": SCHEMA_MISMATCH,
    "INVALID_NAME": INVALID_NAME,
    "INVALID_SCHEMA": INVALID_SCHEMA,
    "CHECKER_ERROR": CHECKER_ERROR,
}
_MODES = (
    "main",
    "empty",
    "reorder",
    "mismatch-dtype",
    "mismatch-names",
    "invalid-name",
    "nan",
)


class ProfileError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def dumps(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"))


def _require_frame(frame: object) -> pl.DataFrame:
    if type(frame) is not pl.DataFrame:
        raise ProfileError("CHECKER_ERROR")
    return frame


def _validate_names(columns: list[str]) -> None:
    if not MIN_COLUMNS <= len(columns) <= MAX_COLUMNS:
        raise ProfileError("INVALID_SCHEMA")
    if len(set(columns)) != len(columns):
        raise ProfileError("INVALID_SCHEMA")
    for name in columns:
        if not isinstance(name, str) or NAME_RE.fullmatch(name) is None:
            raise ProfileError("INVALID_NAME")


def _schema_map(frame: pl.DataFrame) -> dict[str, pl.DataType]:
    columns = list(frame.columns)
    _validate_names(columns)
    return {name: frame.schema[name] for name in columns}


def null_counts(frame: pl.DataFrame) -> dict[str, int]:
    """Return ``DataFrame.null_count()`` as a name-to-count map.

    The count frame is the only source of the numbers. Column order in that
    frame is irrelevant because the result is keyed by name.
    """

    checked = _require_frame(frame)
    _validate_names(list(checked.columns))
    counted = checked.null_count()
    if type(counted) is not pl.DataFrame or counted.height != 1:
        raise ProfileError("CHECKER_ERROR")
    if set(counted.columns) != set(checked.columns):
        raise ProfileError("CHECKER_ERROR")
    values = counted.row(0)
    if len(values) != len(counted.columns):
        raise ProfileError("CHECKER_ERROR")
    result: dict[str, int] = {}
    for name, value in zip(counted.columns, values):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ProfileError("CHECKER_ERROR")
        result[str(name)] = int(value)
    return result


def compare_null_profiles(before: pl.DataFrame, after: pl.DataFrame) -> dict:
    """Compare null counts. Schema equality ignores column order.

    Names must already be unique ASCII identifiers of 1 to 32 characters.
    A different name set or dtype map raises ``SCHEMA_MISMATCH`` and does not
    return counts.
    """

    before_schema = _schema_map(_require_frame(before))
    after_schema = _schema_map(_require_frame(after))
    if before_schema != after_schema:
        raise ProfileError("SCHEMA_MISMATCH")
    before_counts = null_counts(before)
    after_counts = null_counts(after)
    columns = []
    for name in sorted(before_schema):
        prior = before_counts[name]
        later = after_counts[name]
        columns.append(
            {"name": name, "before": prior, "after": later, "delta": later - prior}
        )
    return {"columns": columns}


def main_frames() -> tuple[pl.DataFrame, pl.DataFrame]:
    schema = {"a": pl.Int64, "b": pl.Int64}
    before = pl.DataFrame({"a": [1, None], "b": [None, None]}, schema=schema)
    after = pl.DataFrame({"a": [None, None], "b": [1, None]}, schema=schema)
    return before, after


def empty_frames() -> tuple[pl.DataFrame, pl.DataFrame]:
    schema = {"a": pl.Int64, "b": pl.Int64}
    return pl.DataFrame(schema=schema), pl.DataFrame(schema=schema)


def reordered_frames() -> tuple[pl.DataFrame, pl.DataFrame]:
    before = pl.DataFrame(
        {"b": [None, None], "a": [1, None]},
        schema={"b": pl.Int64, "a": pl.Int64},
    )
    after = pl.DataFrame(
        {"b": [1, None], "a": [None, None]},
        schema={"b": pl.Int64, "a": pl.Int64},
    )
    return before, after


def nan_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {"value": [float("nan"), None]},
        schema={"value": pl.Float64},
    )


def _mismatch_dtype() -> tuple[pl.DataFrame, pl.DataFrame]:
    before = pl.DataFrame(
        {"a": [1, None], "b": [None, None]},
        schema={"a": pl.Int64, "b": pl.Int64},
    )
    after = pl.DataFrame(
        {"a": [None, None], "b": [1, None]},
        schema={"a": pl.Int64, "b": pl.Int32},
    )
    return before, after


def _mismatch_names() -> tuple[pl.DataFrame, pl.DataFrame]:
    before = pl.DataFrame({"a": [1, None]}, schema={"a": pl.Int64})
    after = pl.DataFrame({"secretcol": [1, None]}, schema={"secretcol": pl.Int64})
    return before, after


def _invalid_name_frame() -> pl.DataFrame:
    return pl.DataFrame({"bad-name": [1, None]}, schema={"bad-name": pl.Int64})


def render(mode: str) -> tuple[str, int]:
    try:
        if mode == "main":
            before, after = main_frames()
            return dumps(compare_null_profiles(before, after)), 0
        if mode == "empty":
            before, after = empty_frames()
            return dumps(compare_null_profiles(before, after)), 0
        if mode == "reorder":
            before, after = reordered_frames()
            return dumps(compare_null_profiles(before, after)), 0
        if mode == "mismatch-dtype":
            before, after = _mismatch_dtype()
            compare_null_profiles(before, after)
        elif mode == "mismatch-names":
            before, after = _mismatch_names()
            compare_null_profiles(before, after)
        elif mode == "invalid-name":
            null_counts(_invalid_name_frame())
        elif mode == "nan":
            counts = null_counts(nan_frame())
            return dumps({"null_count": counts["value"]}), 0
        else:
            raise ProfileError("CHECKER_ERROR")
    except ProfileError as exc:
        return _ERRORS.get(exc.code, CHECKER_ERROR), 2
    except Exception:
        return CHECKER_ERROR, 2
    return CHECKER_ERROR, 2


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1 or (args and args[0] not in _MODES):
        print(CHECKER_ERROR)
        return 2
    text, code = render(args[0] if args else "main")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
