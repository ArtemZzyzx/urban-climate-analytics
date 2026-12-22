"""Tests for the ``load_ons_age`` function in :mod:`ons_loader`.

Run standalone with ``python -B test_ons_age.py`` (``-B`` avoids writing
``__pycache__``). The file uses plain ``assert`` statements, so no test framework
is required, though pytest would also collect it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from src.ons_loader import load_ons_age

DATA_DIR = Path(__file__).resolve().parent.parent / "app_data"
ONS_AGE_CSV = DATA_DIR / "ons_age_msoa.csv"

#: Expected cleaned columns for data/ons_age_msoa.csv (6 kept raw fields + pct_65_plus).
ONS_AGE_COLUMNS = [
    "msoa21cd",
    "msoa_name",
    "age_65_74",
    "age_75_84",
    "age_85_plus",
    "total_pop",
    "pct_65_plus",
]

#: Expected number of MSOAs in data/ons_age_msoa.csv.
EXPECTED_ROWS = 7264

#: Expected percentage of residents aged 65+ for row 0 (Hartlepool 001).
ROW_0_CODE = "E02002483"
ROW_0_NAME = "Hartlepool 001"
ROW_0_PCT_65_PLUS = 17.64


def _expect_value_error(path: Path) -> str:
    """Return the ValueError message raised by ``load_ons_age`` for ``path``."""
    try:
        load_ons_age(str(path))
    except ValueError as error:
        message = str(error)
        assert str(path) in message, f"error message should name {path}: {message}"
        return message
    raise AssertionError(f"expected ValueError for {path.name}")


def test_load_ons_age() -> None:
    """The TS007 file cleans to the expected shape, columns and 65+ indicator."""
    frame = load_ons_age(str(ONS_AGE_CSV))

    assert frame.shape == (EXPECTED_ROWS, len(ONS_AGE_COLUMNS)), frame.shape
    assert list(frame.columns) == ONS_AGE_COLUMNS, list(frame.columns)


def test_msoa21cd_is_unique() -> None:
    """Every MSOA appears exactly once, so the frame joins 1:1 to LACS ``code``."""
    frame = load_ons_age(str(ONS_AGE_CSV))

    assert frame["msoa21cd"].is_unique
    assert frame["msoa21cd"].nunique() == EXPECTED_ROWS


def test_row_0_pct_65_plus() -> None:
    """Row 0 is Hartlepool 001 and its 65+ share matches the published value."""
    frame = load_ons_age(str(ONS_AGE_CSV))

    assert frame.loc[0, "msoa21cd"] == ROW_0_CODE
    assert frame.loc[0, "msoa_name"] == ROW_0_NAME
    assert abs(frame.loc[0, "pct_65_plus"] - ROW_0_PCT_65_PLUS) <= 0.01, (
        frame.loc[0, "pct_65_plus"]
    )


def test_no_nulls() -> None:
    """The cleaned frame has no missing values in any column."""
    frame = load_ons_age(str(ONS_AGE_CSV))

    assert not frame.isna().any().any(), frame.isna().sum().to_dict()


def test_error_paths() -> None:
    """A CSV without the required columns raises ValueError naming the file."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        no_columns = tmp_path / "no_columns.csv"
        no_columns.write_text("a,b\n1,2\n", encoding="utf-8")
        drifted_header = tmp_path / "drifted_header.csv"
        drifted_header.write_text(
            "geography,geography code,total\nSomewhere,E02002483,100\n", encoding="utf-8"
        )

        for path in (no_columns, drifted_header):
            print(f"   ValueError as expected for {path.name}: {_expect_value_error(path)}")


def main() -> None:
    """Run every test, then print the shape and first cleaned row of the dataset."""
    tests = (
        test_load_ons_age,
        test_msoa21cd_is_unique,
        test_row_0_pct_65_plus,
        test_no_nulls,
        test_error_paths,
    )
    for test in tests:
        test()
        print(f"PASS {test.__name__}")

    print("\nONS age dataset loaded:\n")
    frame = load_ons_age(str(ONS_AGE_CSV))
    print(f"{ONS_AGE_CSV.name}: shape: {frame.shape}")
    print("first cleaned row:")
    print(frame.head(1).to_string())
    print()


if __name__ == "__main__":
    main()
