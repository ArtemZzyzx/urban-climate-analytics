"""Loader for Met Office LACS (Local Authority Climate Service) climate data.

LACS projections are reported at MSOA level, so the file's ``CODE`` column is
already an MSOA code (e.g. ``E02000001``) and can be joined straight to ONS
``MSOA21CD`` data without a lookup table.

Each LACS file covers one climate measure ("Summer Days", "Tropical Nights", ...)
published as ``"<measure> <scenario> <statistic>"`` columns. The measure prefix is
auto-detected from the file's own columns, so new LACS files (Winter
Precipitation, Frost Days, ...) load without arguments.
"""

from __future__ import annotations

import re
from typing import Final, Iterable

import pandas as pd

#: Identifier columns kept from the raw LACS file (``CODE`` is the MSOA join key).
IDENTIFIER_COLUMNS: Final[tuple[str, ...]] = ("CODE", "NAME")

#: Non-measure columns present in LACS exports; never treated as measure columns.
NON_MEASURE_COLUMNS: Final[tuple[str, ...]] = (
    "OBJECTID",
    "CODE",
    "NAME",
    "Shape__Area",
    "Shape__Length",
)


def _to_snake_case(column_name: str) -> str:
    """Convert a raw LACS column name to snake_case.

    Handles the LACS-specific markup: degree signs in warming levels (``1.5°C``),
    decimal points inside those levels and hyphens in baseline periods
    (``1981-2000``).

    Args:
        column_name: Raw column name from the LACS file, e.g.
            ``"Summer Days 1.5°C upper"``.

    Returns:
        A snake_case column name, e.g. ``"summer_days_1_5c_upper"``.

    Examples:
        >>> _to_snake_case("Summer Days 1.5°C upper")
        'summer_days_1_5c_upper'
        >>> _to_snake_case("Summer Days 1981-2000 lower")
        'summer_days_1981_2000_lower'
    """
    name = column_name.strip().lower().replace("°c", "c").replace("°", "")
    return re.sub(r"[^0-9a-z]+", "_", name).strip("_")


def _detect_measure_prefix(columns: Iterable[str]) -> str:
    """Detect the climate measure prefix shared by all measure columns.

    Measure columns are every column that is not in ``NON_MEASURE_COLUMNS``
    (``OBJECTID``, ``CODE``, ``NAME``, ``Shape__Area``, ``Shape__Length``). Their
    shared leading tokens are the measure prefix, e.g. ``"Summer Days"`` or
    ``"Tropical Nights"``. Detection is token-based, so scenario labels that
    merely share a character prefix (``1981-2000`` vs ``2001-2020``) are never
    mistaken for part of the measure name.

    Args:
        columns: Raw column names of a LACS file, in file order.

    Returns:
        The shared measure prefix, e.g. ``"Summer Days"``.

    Note:
        If every measure column also shares a scenario token (e.g. a file whose
        only columns are ``"Ground Frost Days 1981-2000 ..."``), the detected
        prefix includes that token. This is harmless: renaming always uses each
        column's full raw name, and the prefix is only used to select measures.

    Raises:
        ValueError: If no measure columns exist, if those columns share no
            leading tokens, or if a measure column does not start with the
            detected prefix.

    Examples:
        >>> _detect_measure_prefix(
        ...     ["OBJECTID", "Summer Days 4°C upper", "Summer Days 2°C lower"]
        ... )
        'Summer Days'
    """
    measure_columns = [column for column in columns if column not in NON_MEASURE_COLUMNS]
    if not measure_columns:
        raise ValueError(f"no measure columns found; found only {list(columns)}")

    shared_tokens: list[str] = []
    for tokens in zip(*(column.split() for column in measure_columns)):
        if len(set(tokens)) != 1:
            break
        shared_tokens.append(tokens[0])

    if not shared_tokens:
        raise ValueError(f"no shared measure prefix found in columns {measure_columns}")

    prefix = " ".join(shared_tokens)
    unmatched = [column for column in measure_columns if not column.startswith(prefix)]
    if unmatched:
        raise ValueError(
            f"columns {unmatched} do not start with the detected prefix {prefix!r}"
        )
    return prefix


def load_lacs(filepath: str) -> pd.DataFrame:
    """Load a LACS CSV file and return a cleaned DataFrame.

    Reads the file with pandas' default (dot) decimal separator and UTF-8 BOM
    handling, auto-detects the measure prefix (e.g. ``"Summer Days"``,
    ``"Tropical Nights"``), keeps the MSOA identifier columns plus every measure
    column, and renames all kept columns to snake_case.

    Args:
        filepath: Path to the LACS CSV file, e.g.
            ``"data/summer_days_uk.csv"`` or ``"data/tropical_nights_uk.csv"``.

    Returns:
        A DataFrame with one row per MSOA (``code``, ``name``) plus one column
        per climate measure, e.g. ``summer_days_1_5c_upper`` or
        ``tropical_nights_1981_2000_lower``. All rows are returned; no
        geographic filtering (e.g. to Bristol) is applied.

    Raises:
        ValueError: If the file lacks a ``CODE``/``NAME`` column, or if no
            measure prefix can be detected from its columns.
    """
    frame = pd.read_csv(filepath, encoding="utf-8-sig")

    # Defence in depth: drop a byte-order mark should it survive encoding handling.
    frame.columns = [str(column).strip().lstrip("\ufeff") for column in frame.columns]

    missing = [column for column in IDENTIFIER_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(
            f"{filepath}: missing expected column(s) {missing}; found {list(frame.columns)}"
        )

    try:
        measure_prefix = _detect_measure_prefix(frame.columns)
    except ValueError as error:
        raise ValueError(f"{filepath}: {error}") from error

    measure_columns = [
        column
        for column in frame.columns
        if column.startswith(measure_prefix) and column not in IDENTIFIER_COLUMNS
    ]

    frame = frame[list(IDENTIFIER_COLUMNS) + measure_columns]
    frame.columns = [_to_snake_case(column) for column in frame.columns]
    return frame
