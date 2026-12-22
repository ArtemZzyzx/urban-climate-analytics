"""Tests for the ``load_ons_health`` function in :mod:`ons_loader`.

Run standalone with ``python -B test_ons_health.py`` (``-B`` avoids writing
``__pycache__``). The file uses plain ``assert`` statements, so no test framework
is required, though pytest would also collect it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from src.ons_loader import load_ons_health

DATA_DIR = Path(__file__).resolve().parent.parent / "app_data"
ONS_HEALTH_CSV = DATA_DIR / "ons_health_msoa.csv"

#: Expected cleaned columns for data/ons_health_msoa.csv (5 kept raw fields + pct_bad_health).
ONS_HEALTH_COLUMNS = [
    "msoa21cd",
    "msoa_name",
    "total_pop",
    "bad_health",
    "very_bad_health",
    "pct_bad_health",
]

#: Expected number of MSOAs in data/ons_health_msoa.csv.
EXPECTED_ROWS = 7264

#: Expected percentage of residents in bad or very bad health for row 0
#: (City of London 001): (186 + 47) / 8583 * 100.
ROW_0_CODE = "E02000001"
ROW_0_NAME = "City of London 001"
ROW_0_PCT_BAD_HEALTH = 2.71


def _expect_value_error(path: Path) -> str:
    """Return the ValueError message raised by ``load_ons_health`` for ``path``."""
    try:
        load_ons_health(str(path))
    except ValueError as error:
        message = str(error)
        assert str(path) in message, f"error message should name {path}: {message}"
        return message
    raise AssertionError(f"expected ValueError for {path.name}")


def test_load_ons_health() -> None:
    """The health file cleans to the expected shape and column names."""
    frame = load_ons_health(str(ONS_HEALTH_CSV))

    assert frame.shape == (EXPECTED_ROWS, len(ONS_HEALTH_COLUMNS)), frame.shape
    assert list(frame.columns) == ONS_HEALTH_COLUMNS, list(frame.columns)


def test_msoa21cd_is_unique() -> None:
    """Every MSOA appears exactly once, so the frame joins 1:1 to LACS ``code``."""
    frame = load_ons_health(str(ONS_HEALTH_CSV))

    assert frame["msoa21cd"].is_unique
    assert frame["msoa21cd"].nunique() == EXPECTED_ROWS


def test_row_0_pct_bad_health() -> None:
    """Row 0 is City of London 001 and its bad/very bad share matches the data."""
    frame = load_ons_health(str(ONS_HEALTH_CSV))

    assert frame.loc[0, "msoa21cd"] == ROW_0_CODE
    assert frame.loc[0, "msoa_name"] == ROW_0_NAME
    assert abs(frame.loc[0, "pct_bad_health"] - ROW_0_PCT_BAD_HEALTH) <= 0.01, (
        frame.loc[0, "pct_bad_health"]
    )


def test_pct_bad_health_formula() -> None:
    """``pct_bad_health`` equals (bad + very bad) / total_pop * 100 for every row."""
    frame = load_ons_health(str(ONS_HEALTH_CSV))

    expected = (frame["bad_health"] + frame["very_bad_health"]) / frame["total_pop"] * 100
    assert frame["pct_bad_health"].round(10).equals(expected.round(10))


def test_no_nulls() -> None:
    """The cleaned frame has no missing values in any column."""
    frame = load_ons_health(str(ONS_HEALTH_CSV))

    assert not frame.isna().any().any(), frame.isna().sum().to_dict()


def test_error_paths() -> None:
    """A CSV without the required columns raises ValueError naming the file."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        no_columns = tmp_path / "no_columns.csv"
        no_columns.write_text("a,b\n1,2\n", encoding="utf-8")
        drifted_header = tmp_path / "drifted_header.csv"
        drifted_header.write_text(
            "geography,geography code,total\nSomewhere,E02000001,100\n", encoding="utf-8"
        )

        for path in (no_columns, drifted_header):
            print(f"   ValueError as expected for {path.name}: {_expect_value_error(path)}")


def main() -> None:
    """Run every test, then print the shape and first cleaned row of the dataset."""
    tests = (
        test_load_ons_health,
        test_msoa21cd_is_unique,
        test_row_0_pct_bad_health,
        test_pct_bad_health_formula,
        test_no_nulls,
        test_error_paths,
    )
    for test in tests:
        test()
        print(f"PASS {test.__name__}")

    print("\nONS health dataset loaded:\n")
    frame = load_ons_health(str(ONS_HEALTH_CSV))
    print(f"{ONS_HEALTH_CSV.name}: shape: {frame.shape}")
    print("first cleaned row:")
    print(frame.head(1).to_string())
    print()


if __name__ == "__main__":
    main()
