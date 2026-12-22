"""Tests for :mod:`prioritisation`.

Run standalone with ``python -B test_prioritisation.py`` (``-B`` avoids writing
``__pycache__``). The file uses plain ``assert`` statements, so no test framework
is required, though pytest would also collect it.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.lacs_loader import load_lacs
from src.ons_loader import load_ons_age, load_ons_health
from src.prioritisation import (
    ALPHA,
    BRISTOL_NAME_PREFIX,
    DEFAULT_CITY_CODE_PREFIX,
    INDICATOR_WEIGHT,
    OUTPUT_COLUMNS,
    compute_priority,
    msoa_codes_by_name,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "app_data"

#: Bristol has 57 MSOAs (Bristol 001 ... Bristol 057) in the 2021 MSOA release.
EXPECTED_BRISTOL_MSOAS = 57

#: (raw indicator, normalised column) pairs, in module order.
INDICATOR_PAIRS = (
    ("summer_days_2c_upper", "norm_summer_days"),
    ("tropical_nights_2c_upper", "norm_tropical_nights"),
    ("pct_65_plus", "norm_pct_65_plus"),
    ("pct_bad_health", "norm_pct_bad_health"),
)

#: Synthetic MSOA codes for the edge-case frames (constant indicators).
EDGE_CODES = [f"{DEFAULT_CITY_CODE_PREFIX}{position:02d}" for position in range(3)]


def build_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load the four raw files, combining the two LACS measures into one frame."""
    summer = load_lacs(str(DATA_DIR / "summer_days_uk.csv"))
    tropical = load_lacs(str(DATA_DIR / "tropical_nights_uk.csv"))
    lacs_df = summer[["code", "name", "summer_days_2c_upper"]].merge(
        tropical[["code", "tropical_nights_2c_upper"]],
        on="code",
        how="inner",
        validate="one_to_one",
    )
    return (
        lacs_df,
        load_ons_age(str(DATA_DIR / "ons_age_msoa.csv")),
        load_ons_health(str(DATA_DIR / "ons_health_msoa.csv")),
    )


def build_edge_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return three synthetic frames in which every indicator is constant."""
    return (
        pd.DataFrame(
            {
                "code": EDGE_CODES,
                "name": [f"Bristol edge {position}" for position in range(3)],
                "summer_days_2c_upper": [30.0] * 3,
                "tropical_nights_2c_upper": [5.0] * 3,
            }
        ),
        pd.DataFrame({"msoa21cd": EDGE_CODES, "pct_65_plus": [20.0] * 3}),
        pd.DataFrame({"msoa21cd": EDGE_CODES, "pct_bad_health": [3.0] * 3}),
    )


def _expect_value_error(label: str, case) -> str:
    """Return the ``ValueError`` message raised by ``case()``, or fail the test."""
    try:
        case()
    except ValueError as error:
        return str(error)
    raise AssertionError(f"expected ValueError for {label}")


def test_bristol_codes_from_ons_age() -> None:
    """The Bristol scope is the 57 MSOAs named ``Bristol <n>`` in the ONS age file."""
    ons_age_df = build_inputs()[1]
    codes = msoa_codes_by_name(ons_age_df)

    assert len(codes) == EXPECTED_BRISTOL_MSOAS, len(codes)
    assert len(set(codes)) == EXPECTED_BRISTOL_MSOAS, "codes should be unique"
    assert all(isinstance(code, str) for code in codes)

    names = ons_age_df.set_index("msoa21cd")["msoa_name"]
    assert all(names[code].startswith(BRISTOL_NAME_PREFIX) for code in codes)


def test_bristol_scope_is_exact_not_prefix() -> None:
    """An explicit code list scores exactly those MSOAs, all named Bristol."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()
    codes = msoa_codes_by_name(ons_age_df)

    result = compute_priority(lacs_df, ons_age_df, ons_health_df, msoa_codes=codes)

    assert len(result) == EXPECTED_BRISTOL_MSOAS, len(result)
    assert set(result["code"]) == set(codes), set(codes) ^ set(result["code"])
    assert result["name"].str.startswith(BRISTOL_NAME_PREFIX).all(), result["name"].tolist()

    prefixed = sum(code.startswith(DEFAULT_CITY_CODE_PREFIX) for code in codes)
    assert prefixed < EXPECTED_BRISTOL_MSOAS, (
        "the E020030 prefix on its own must not be able to cover Bristol"
    )


def test_prefix_fallback_selects_a_wider_area() -> None:
    """Without ``msoa_codes`` the prefix fallback mixes in other local authorities."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()

    result = compute_priority(lacs_df, ons_age_df, ons_health_df)

    assert len(result) > EXPECTED_BRISTOL_MSOAS, len(result)
    assert not result["name"].str.startswith(BRISTOL_NAME_PREFIX).all(), (
        "the E020030 block should include MSOAs outside Bristol"
    )

    same = compute_priority(
        lacs_df,
        ons_age_df,
        ons_health_df,
        msoa_codes=None,
        city_code_prefix=DEFAULT_CITY_CODE_PREFIX,
    )
    assert result.equals(same), "the default call should be the prefix fallback"


def test_ranking_rules() -> None:
    """Sorted descending, rank 1..n, product formula, norms inside [ALPHA, 1+ALPHA]."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()
    result = compute_priority(
        lacs_df, ons_age_df, ons_health_df, msoa_codes=msoa_codes_by_name(ons_age_df)
    )

    assert list(result.columns) == list(OUTPUT_COLUMNS), list(result.columns)
    assert result["priority_score"].is_monotonic_decreasing
    assert list(result["rank"]) == list(range(1, len(result) + 1))
    assert (
        result["priority_score"] == result["climate_risk"] * result["vulnerability"]
    ).all()
    for _, normalised in INDICATOR_PAIRS:
        assert result[normalised].between(ALPHA, 1.0 + ALPHA).all(), normalised


def test_indicators_reproduce_the_raw_data() -> None:
    """Recompute the top MSOAs' norms and indices straight from the raw frames."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()
    codes = msoa_codes_by_name(ons_age_df)
    result = compute_priority(lacs_df, ons_age_df, ons_health_df, msoa_codes=codes)

    age_city = ons_age_df.loc[ons_age_df["msoa21cd"].isin(codes), ["msoa21cd", "pct_65_plus"]]
    health_city = ons_health_df.loc[
        ons_health_df["msoa21cd"].isin(codes), ["msoa21cd", "pct_bad_health"]
    ]
    merged = (
        lacs_df[lacs_df["code"].isin(codes)]
        .merge(age_city, left_on="code", right_on="msoa21cd")
        .merge(health_city, left_on="code", right_on="msoa21cd")
    )
    assert len(merged) == len(result), (len(merged), len(result))

    for _, row in result.head(10).iterrows():
        source = merged[merged["code"] == row["code"]].iloc[0]
        expected: dict[str, float] = {}
        for raw, normalised in INDICATOR_PAIRS:
            minimum, maximum = merged[raw].min(), merged[raw].max()
            expected[normalised] = (source[raw] - minimum) / (maximum - minimum) + ALPHA
            assert abs(row[normalised] - expected[normalised]) < 1e-12, (row["code"], normalised)

        risk = INDICATOR_WEIGHT * (
            expected["norm_summer_days"] + expected["norm_tropical_nights"]
        )
        vulnerability = INDICATOR_WEIGHT * (
            expected["norm_pct_65_plus"] + expected["norm_pct_bad_health"]
        )
        assert abs(row["climate_risk"] - risk) < 1e-12
        assert abs(row["vulnerability"] - vulnerability) < 1e-12
        assert abs(row["priority_score"] - risk * vulnerability) < 1e-15


def test_constant_indicators() -> None:
    """``max == min`` normalises to 0.0, so with ALPHA every score becomes ALPHA ** 2."""
    result = compute_priority(*build_edge_frames())

    for _, normalised in INDICATOR_PAIRS:
        assert (result[normalised] == ALPHA).all(), normalised
    assert (result["climate_risk"] == ALPHA).all()
    assert (result["vulnerability"] == ALPHA).all()
    assert (result["priority_score"] == ALPHA * ALPHA).all()
    assert list(result["rank"]) == [1, 2, 3]


def test_single_msoa_city() -> None:
    """A one-MSOA scope still ranks, because ALPHA keeps the score non-zero."""
    result = compute_priority(*(frame.head(1) for frame in build_edge_frames()))

    assert len(result) == 1
    assert result.loc[0, "rank"] == 1
    assert result.loc[0, "priority_score"] == ALPHA * ALPHA


def test_msoa_codes_take_precedence_over_the_prefix() -> None:
    """``msoa_codes`` wins over ``city_code_prefix``, which is then ignored."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()
    codes = msoa_codes_by_name(ons_age_df)

    result = compute_priority(
        lacs_df, ons_age_df, ons_health_df, msoa_codes=codes, city_code_prefix="E099999"
    )

    assert len(result) == EXPECTED_BRISTOL_MSOAS
    assert set(result["code"]) == set(codes)


def test_error_paths() -> None:
    """Empty scopes, unknown codes and missing columns all raise ``ValueError``."""
    lacs_df, ons_age_df, ons_health_df = build_inputs()
    edge_frames = build_edge_frames()

    cases = {
        "unmatched prefix": lambda: compute_priority(*edge_frames, city_code_prefix="E099999"),
        "empty code list": lambda: compute_priority(*edge_frames, msoa_codes=[]),
        "unknown MSOA code": lambda: compute_priority(*edge_frames, msoa_codes=["E09999999"]),
        "missing LACS indicator": lambda: compute_priority(
            lacs_df[["code", "name", "summer_days_2c_upper"]],
            ons_age_df,
            ons_health_df,
            msoa_codes=msoa_codes_by_name(ons_age_df),
        ),
        "missing ONS column": lambda: compute_priority(
            lacs_df, ons_age_df[["msoa21cd"]], ons_health_df
        ),
        "no ONS name match": lambda: msoa_codes_by_name(ons_age_df, name_prefix="Narnia"),
    }
    for label, case in cases.items():
        print(f"   ValueError as expected for {label}: {_expect_value_error(label, case)}")


def main() -> None:
    """Run every test, then print the Bristol top 10 produced by the ranking."""
    tests = (
        test_bristol_codes_from_ons_age,
        test_bristol_scope_is_exact_not_prefix,
        test_prefix_fallback_selects_a_wider_area,
        test_ranking_rules,
        test_indicators_reproduce_the_raw_data,
        test_constant_indicators,
        test_single_msoa_city,
        test_msoa_codes_take_precedence_over_the_prefix,
        test_error_paths,
    )
    for test in tests:
        test()
        print(f"PASS {test.__name__}")

    lacs_df, ons_age_df, ons_health_df = build_inputs()
    codes = msoa_codes_by_name(ons_age_df)
    result = compute_priority(lacs_df, ons_age_df, ons_health_df, msoa_codes=codes)

    top10 = result.head(10).copy()
    assert top10["name"].str.startswith(BRISTOL_NAME_PREFIX).all(), top10["name"].tolist()
    for column in ("priority_score", "climate_risk", "vulnerability"):
        top10[column] = top10[column].round(6)
    for _, normalised in INDICATOR_PAIRS:
        top10[normalised] = top10[normalised].round(4)

    print(
        f"\nBristol scope: {len(codes)} explicit MSOA codes"
        f" ({codes[0]} ... {codes[-1]}); rows scored: {len(result)}\n"
    )
    print(f"Top 10 of {len(result)} Bristol MSOAs by priority_score:")
    print(top10[list(OUTPUT_COLUMNS)].to_string(index=False, line_width=250))
    print(
        f"\nall top-10 names start with '{BRISTOL_NAME_PREFIX}': "
        f"{bool(top10['name'].str.startswith(BRISTOL_NAME_PREFIX).all())}"
    )
    print()


if __name__ == "__main__":
    main()
