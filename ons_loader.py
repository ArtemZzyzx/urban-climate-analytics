"""Loader for ONS demographic vulnerability indicators at MSOA level.

The MVP ONS indicators come from the ONS TS007 (age by single year) release. In
that file the MSOA identifier column is named ``"geography code"`` -- *not*
``MSOA21CD`` -- so this loader renames it to ``msoa21cd``. The rename is pure
bookkeeping: the values are already MSOA codes (e.g. ``E02002483``), so the
loaded frame joins directly to LACS ``code`` on the MSOA **value**, with no
crosswalk table and no aggregation.

Age is published as person counts in banded and single-year columns. Only the
bands needed for the 65+ vulnerability indicator are kept:

* ``"Age: Aged 65 to 74 years; measures: Value"`` -> ``age_65_74``
* ``"Age: Aged 75 to 84 years; measures: Value"`` -> ``age_75_84``
* ``"Age: Aged 85 years and over; measures: Value"`` -> ``age_85_plus``

Those three bands are non-overlapping and cover everyone aged 65+ exactly once
(verified against the single-year columns), so they can be summed safely.

The companion :func:`load_ons_health` reads the ONS Census 2021 general health
release (the ``"General health: ..."`` columns). That file uses the same
``"geography code"`` MSOA identifier, so the loader applies the same rename and
derives the ``pct_bad_health`` vulnerability indicator.
"""

from __future__ import annotations

from typing import Final

import pandas as pd

#: Raw ONS column name -> cleaned snake_case name. The raw ``"geography code"``
#: column holds the MSOA code, so it becomes the project-wide ``msoa21cd``.
ONS_AGE_COLUMN_MAP: Final[dict[str, str]] = {
    "geography code": "msoa21cd",
    "geography": "msoa_name",
    "Age: Aged 65 to 74 years; measures: Value": "age_65_74",
    "Age: Aged 75 to 84 years; measures: Value": "age_75_84",
    "Age: Aged 85 years and over; measures: Value": "age_85_plus",
    "Age: Total; measures: Value": "total_pop",
}

#: Columns of the cleaned frame, in order, before ``pct_65_plus`` is appended.
OUTPUT_COLUMNS: Final[tuple[str, ...]] = (
    "msoa21cd",
    "msoa_name",
    "age_65_74",
    "age_75_84",
    "age_85_plus",
    "total_pop",
)

#: The three age bands that together make up the 65+ population.
AGE_65_PLUS_COLUMNS: Final[tuple[str, ...]] = ("age_65_74", "age_75_84", "age_85_plus")

#: Raw ONS column name -> cleaned snake_case name for the general health file.
#: The raw ``"geography code"`` column holds the MSOA code, so it becomes the
#: project-wide ``msoa21cd``, matching :data:`ONS_AGE_COLUMN_MAP`.
ONS_HEALTH_COLUMN_MAP: Final[dict[str, str]] = {
    "geography code": "msoa21cd",
    "geography": "msoa_name",
    "General health: Total: All usual residents": "total_pop",
    "General health: Bad health": "bad_health",
    "General health: Very bad health": "very_bad_health",
}

#: Columns of the cleaned health frame, in order, before ``pct_bad_health`` is
#: appended.
HEALTH_OUTPUT_COLUMNS: Final[tuple[str, ...]] = (
    "msoa21cd",
    "msoa_name",
    "total_pop",
    "bad_health",
    "very_bad_health",
)

#: The two health categories that together make up the bad/very bad indicator.
BAD_HEALTH_COLUMNS: Final[tuple[str, ...]] = ("bad_health", "very_bad_health")


def load_ons_age(filepath: str) -> pd.DataFrame:
    """Load an ONS TS007 age file and return MSOA-level 65+ indicators.

    Reads the file with pandas' default settings (no header rows to skip), keeps
    the MSOA identifier plus the 65+ age bands and the total population, renames
    the kept columns to snake_case and adds ``pct_65_plus``. The raw
    ``"geography code"`` column is renamed to ``msoa21cd`` so the frame joins
    directly to LACS ``code`` on the MSOA value.

    Args:
        filepath: Path to the ONS age CSV file, e.g. ``"data/ons_age_msoa.csv"``.

    Returns:
        A DataFrame with one row per MSOA and the columns ``msoa21cd``,
        ``msoa_name``, ``age_65_74``, ``age_75_84``, ``age_85_plus``,
        ``total_pop`` (all person counts from the 2021 Census) and
        ``pct_65_plus`` = ``(age_65_74 + age_75_84 + age_85_plus) / total_pop *
        100``. All rows are returned; no geographic filtering (e.g. to Bristol)
        is applied.

    Raises:
        ValueError: If the file is missing any of the required columns, e.g. when
            passed a non-TS007 CSV or a file whose header has drifted.

    Note:
        ``total_pop`` is never zero in the published TS007 file (minimum 2,058),
        so ``pct_65_plus`` is always finite. The division is deliberately left
        unguarded: a hypothetical zero-population MSOA would yield ``inf``/``NaN``
        rather than being silently coerced to 0.
    """
    frame = pd.read_csv(filepath, encoding="utf-8-sig")

    # Defence in depth: drop a byte-order mark should it survive encoding handling.
    frame.columns = [str(column).strip().lstrip("\ufeff") for column in frame.columns]

    missing = [column for column in ONS_AGE_COLUMN_MAP if column not in frame.columns]
    if missing:
        raise ValueError(
            f"{filepath}: missing expected column(s) {missing}; found {list(frame.columns)}"
        )

    frame = frame.rename(columns=ONS_AGE_COLUMN_MAP)[list(OUTPUT_COLUMNS)]
    frame["pct_65_plus"] = (
        frame[list(AGE_65_PLUS_COLUMNS)].sum(axis=1) / frame["total_pop"]
    ) * 100
    return frame


def load_ons_health(filepath: str) -> pd.DataFrame:
    """Load an ONS general health file and return MSOA-level health indicators.

    Reads the file with pandas' default settings (no header rows to skip), keeps
    the MSOA identifier plus the total population and the two worst health
    categories, renames the kept columns to snake_case and adds
    ``pct_bad_health``. The raw ``"geography code"`` column is renamed to
    ``msoa21cd`` so the frame joins directly to LACS ``code`` on the MSOA value.

    Args:
        filepath: Path to the ONS health CSV file, e.g.
            ``"data/ons_health_msoa.csv"``.

    Returns:
        A DataFrame with one row per MSOA and the columns ``msoa21cd``,
        ``msoa_name``, ``total_pop``, ``bad_health``, ``very_bad_health`` (all
        person counts from the 2021 Census) and ``pct_bad_health`` =
        ``(bad_health + very_bad_health) / total_pop * 100``. All rows are
        returned; no geographic filtering (e.g. to Bristol) is applied.

    Raises:
        ValueError: If the file is missing any of the required columns, e.g. when
            passed a non-health CSV or a file whose header has drifted.

    Note:
        ``total_pop`` is never zero in the published file (minimum 2,054), so
        ``pct_bad_health`` is always finite. The division is deliberately left
        unguarded: a hypothetical zero-population MSOA would yield ``inf``/``NaN``
        rather than being silently coerced to 0.
    """
    frame = pd.read_csv(filepath, encoding="utf-8-sig")

    # Defence in depth: drop a byte-order mark should it survive encoding handling.
    frame.columns = [str(column).strip().lstrip("\ufeff") for column in frame.columns]

    missing = [
        column for column in ONS_HEALTH_COLUMN_MAP if column not in frame.columns
    ]
    if missing:
        raise ValueError(
            f"{filepath}: missing expected column(s) {missing}; found {list(frame.columns)}"
        )

    frame = frame.rename(columns=ONS_HEALTH_COLUMN_MAP)[list(HEALTH_OUTPUT_COLUMNS)]
    frame["pct_bad_health"] = (
        frame[list(BAD_HEALTH_COLUMNS)].sum(axis=1) / frame["total_pop"]
    ) * 100
    return frame
