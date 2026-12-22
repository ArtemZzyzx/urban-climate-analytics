"""Tests for :mod:`lacs_loader`.

Run standalone with ``python -B test_lacs_loader.py`` (``-B`` avoids writing
``__pycache__``). The file uses plain ``assert`` statements, so no test framework
is required, though pytest would also collect it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd

from src.lacs_loader import _detect_measure_prefix, load_lacs

DATA_DIR = Path(__file__).resolve().parent.parent / "app_data"
SUMMER_CSV = DATA_DIR / "summer_days_uk.csv"
TROPICAL_CSV = DATA_DIR / "tropical_nights_uk.csv"

#: Scenario labels as they appear in the cleaned column names.
SCENARIOS = ("1981_2000", "2001_2020", "1_5c", "2c", "2_5c", "3c", "3_5c", "4c")

#: Expected cleaned columns for data/summer_days_uk.csv (26 = 2 identifiers + 24 measures).
SUMMER_COLUMNS = [
    "code",
    "name",
    "summer_days_1981_2000_lower",
    "summer_days_1981_2000_median",
    "summer_days_1981_2000_upper",
    "summer_days_2001_2020_lower",
    "summer_days_2001_2020_median",
    "summer_days_2001_2020_upper",
    "summer_days_1_5c_lower",
    "summer_days_1_5c_median",
    "summer_days_1_5c_upper",
    "summer_days_2c_lower",
    "summer_days_2c_median",
    "summer_days_2c_upper",
    "summer_days_2_5c_lower",
    "summer_days_2_5c_median",
    "summer_days_2_5c_upper",
    "summer_days_3c_lower",
    "summer_days_3c_median",
    "summer_days_3c_upper",
    "summer_days_3_5c_lower",
    "summer_days_3_5c_median",
    "summer_days_3_5c_upper",
    "summer_days_4c_lower",
    "summer_days_4c_median",
    "summer_days_4c_upper",
]

#: Expected cleaned columns for data/tropical_nights_uk.csv, same grid as Summer Days.
TROPICAL_COLUMNS = [name.replace("summer_days", "tropical_nights") for name in SUMMER_COLUMNS]

#: (lower, median, upper) per scenario, read from each file's first two rows.
SUMMER_ROW_0 = [(23, 25, 26), (31, 37, 46), (34, 41, 50), (36, 51, 57), (41, 58, 69), (53, 66, 78), (68, 77, 91), (80, 86, 102)]
SUMMER_ROW_1 = [(21, 22, 23), (29, 35, 43), (33, 39, 49), (34, 48, 55), (38, 54, 66), (51, 63, 76), (65, 74, 89), (78, 83, 100)]
TROPICAL_ROW_0 = [(0, 0, 0), (0, 2, 4), (0, 2, 4), (1, 4, 6), (1, 5, 6), (4, 8, 12), (6, 11, 16), (8, 16, 22)]
TROPICAL_ROW_1 = [(0, 0, 0), (0, 0, 1), (0, 0, 1), (0, 1, 1), (0, 1, 2), (1, 2, 4), (2, 4, 6), (3, 6, 8)]

EXPECTED_ROWS = 8678
EXPECTED_MEASURES = 24
def _assert_scenario_values(
    frame: pd.DataFrame,
    prefix: str,
    row_position: int,
    expected: list[tuple[int, int, int]],
) -> None:
    """Assert the (lower, median, upper) triplets for one row match ``expected``."""
    for scenario, (lower, median, upper) in zip(SCENARIOS, expected):
        measured = (
            frame.loc[row_position, f"{prefix}_{scenario}_lower"],
            frame.loc[row_position, f"{prefix}_{scenario}_median"],
            frame.loc[row_position, f"{prefix}_{scenario}_upper"],
        )
        assert measured == (lower, median, upper), (
            f"row {row_position}, scenario {scenario}: "
            f"expected {(lower, median, upper)}, got {measured}"
        )


def _expect_value_error(path: Path) -> str:
    """Return the ValueError message raised by ``load_lacs`` for ``path``."""
    try:
        load_lacs(str(path))
    except ValueError as error:
        message = str(error)
        assert path.name in message, f"error message should name {path.name}: {message}"
        return message
    raise AssertionError(f"expected ValueError for {path.name}")


def test_detect_measure_prefix() -> None:
    """The prefix is the shared leading tokens of the measure columns."""
    assert (
        _detect_measure_prefix(
            [
                "OBJECTID",
                "CODE",
                "NAME",
                "Summer Days 1.5°C upper",
                "Summer Days 2°C lower",
                "Shape__Area",
                "Shape__Length",
            ]
        )
        == "Summer Days"
    )
    assert (
        _detect_measure_prefix(
            ["CODE", "NAME", "Tropical Nights 1981-2000 lower", "Tropical Nights 4°C upper"]
        )
        == "Tropical Nights"
    )
    # Token-based, not character-based: a character prefix would wrongly give "Frost Days 1981-2000".
    assert (
        _detect_measure_prefix(
            ["Frost Days 4°C lower", "Frost Days 2001-2020 lower", "Frost Days 1981-2000 upper"]
        )
        == "Frost Days"
    )


def test_load_summer_days() -> None:
    """Summer Days cleans to the expected 26 columns, values and dtypes."""
    frame = load_lacs(str(SUMMER_CSV))

    assert frame.shape == (EXPECTED_ROWS, 2 + EXPECTED_MEASURES), frame.shape
    assert list(frame.columns) == SUMMER_COLUMNS, list(frame.columns)
    _assert_scenario_values(frame, "summer_days", 0, SUMMER_ROW_0)
    _assert_scenario_values(frame, "summer_days", 1, SUMMER_ROW_1)

    assert frame.loc[0, "code"] == "E02000001"
    assert frame.loc[0, "name"] == "City of London 001"
    assert frame["code"].is_unique
    assert not frame.isna().any().any()
    assert all(
        pd.api.types.is_integer_dtype(dtype)
        for dtype in frame.dtypes.drop(index=["code", "name"])
    )
    assert "OBJECTID" not in frame.columns
    assert "Shape__Area" not in frame.columns


def test_load_tropical_nights() -> None:
    """Tropical Nights cleans to the same grid with the detected prefix."""
    frame = load_lacs(str(TROPICAL_CSV))

    assert frame.shape == (EXPECTED_ROWS, 2 + EXPECTED_MEASURES), frame.shape
    assert list(frame.columns) == TROPICAL_COLUMNS, list(frame.columns)
    _assert_scenario_values(frame, "tropical_nights", 0, TROPICAL_ROW_0)
    _assert_scenario_values(frame, "tropical_nights", 1, TROPICAL_ROW_1)

    assert frame.loc[0, "code"] == "E02000001"
    assert frame.loc[0, "name"] == "City of London 001"
    assert frame["code"].is_unique
    assert not frame.isna().any().any()
    assert "tropical_nights_1_5c_upper" in frame.columns
    assert "summer_days_1_5c_upper" not in frame.columns


def test_codes_align_across_files() -> None:
    """Both datasets cover the same MSOAs, so they align row for row."""
    summer_codes = set(load_lacs(str(SUMMER_CSV))["code"])
    tropical_codes = set(load_lacs(str(TROPICAL_CSV))["code"])
    assert summer_codes == tropical_codes
    assert len(summer_codes) == EXPECTED_ROWS


def test_other_datasets_load_without_arguments() -> None:
    """Future LACS files (Winter Precipitation, Frost Days) need no code changes."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        precipitation = Path(tmp_dir) / "winter_precipitation_uk.csv"
        precipitation.write_text(
            "\ufeffOBJECTID,CODE,NAME,Winter Precipitation 1981-2000 mean,"
            "Winter Precipitation 4°C mean,Shape__Area,Shape__Length\n"
            "1,E02000001,City of London 001,12.5,18.25,1.0,2.0\n",
            encoding="utf-8",
        )
        frost = Path(tmp_dir) / "frost_days_uk.csv"
        frost.write_text(
            "\ufeffCODE,NAME,Ground Frost Days 1981-2000 lower,"
            "Ground Frost Days 1981-2000 upper\nE02000001,City of London 001,3,9\n",
            encoding="utf-8",
        )

        precipitation_frame = load_lacs(str(precipitation))
        assert list(precipitation_frame.columns) == [
            "code",
            "name",
            "winter_precipitation_1981_2000_mean",
            "winter_precipitation_4c_mean",
        ], list(precipitation_frame.columns)
        assert precipitation_frame.loc[0, "winter_precipitation_4c_mean"] == 18.25

        frost_frame = load_lacs(str(frost))
        assert list(frost_frame.columns) == [
            "code",
            "name",
            "ground_frost_days_1981_2000_lower",
            "ground_frost_days_1981_2000_upper",
        ], list(frost_frame.columns)


def test_error_paths() -> None:
    """Missing identifiers, no measures and an undetectable prefix all raise ValueError."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        no_identifiers = tmp_path / "no_identifiers.csv"
        no_identifiers.write_text("a,b\n1,2\n", encoding="utf-8")
        reserved_only = tmp_path / "reserved_only.csv"
        reserved_only.write_text(
            "CODE,NAME,OBJECTID,Shape__Area,Shape__Length\nE02000001,City,1,2.0,3.0\n",
            encoding="utf-8",
        )
        mixed_columns = tmp_path / "mixed_columns.csv"
        mixed_columns.write_text("CODE,NAME,Notes,Other\nE02000001,City,x,y\n", encoding="utf-8")

        for path in (no_identifiers, reserved_only, mixed_columns):
            print(f"   ValueError as expected for {path.name}: {_expect_value_error(path)}")


def main() -> None:
    """Run every test, then print the shape and first cleaned row of both datasets."""
    tests = (
        test_detect_measure_prefix,
        test_load_summer_days,
        test_load_tropical_nights,
        test_codes_align_across_files,
        test_other_datasets_load_without_arguments,
        test_error_paths,
    )
    for test in tests:
        test()
        print(f"PASS {test.__name__}")

    print("\nBoth datasets loaded with the same call style:\n")
    for path in (SUMMER_CSV, TROPICAL_CSV):
        raw_columns = pd.read_csv(path, encoding="utf-8-sig", nrows=0).columns
        frame = load_lacs(str(path))
        print(f"{path.name}: detected prefix {_detect_measure_prefix(raw_columns)!r}")
        print(f"shape: {frame.shape}")
        print("first cleaned row:")
        print(frame.head(1).to_string())
        print()


if __name__ == "__main__":
    main()
