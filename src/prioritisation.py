"""Prioritisation scoring: which MSOAs should the council act in first?

The MVP score combines climate hazard with demographic vulnerability into a
single ranked list. It is deliberately a **product**, not a sum::

    priority_score = climate_risk * vulnerability

so an area only ranks highly when it is *both* exposed to climate hazard *and*
home to a population that struggles to cope with it. A very hot MSOA full of
young, healthy residents scores low; so does a vulnerable MSOA that stays cool.

Methodology
-----------
* **Climate risk** -- the LACS ``2°C upper`` warming scenario, the risk-averse
  baseline: the upper estimate of a 2 °C world, rather than the median of a
  hotter scenario. Two indicators: Summer Days and Tropical Nights.
* **Vulnerability** -- two ONS Census 2021 indicators, % aged 65+ and % of
  residents in bad or very bad health.
* **Min-max normalisation** -- each of the four indicators is rescaled to
  ``[0, 1]`` across the filtered city MSOAs, so indicators reported in different
  units (days vs %) can be combined. Where an indicator is constant
  (``max == min``) every value becomes ``0.0``.
* **ALPHA offset** -- a small constant (:data:`ALPHA`, ``0.0001``) is added to
  every normalised indicator so that a tie still yields a non-zero, rankable
  score instead of collapsing to zero (and so a single-MSOA city can still be
  scored).
* **Equal weights** -- the two indicators inside each index carry the same
  weight (:data:`INDICATOR_WEIGHT`, ``0.5``).

City scope
----------
The city is selected either by an explicit list of MSOA codes (``msoa_codes`` --
exact, and the recommended way) or, as a fallback, by a single MSOA code prefix
(``city_code_prefix``). A prefix is a blunt instrument: the default ``E020030``
also matches MSOAs of Bath and North East Somerset, North Somerset and South
Gloucestershire, and misses the 8 Bristol MSOAs whose codes start ``E020069``.
Bristol is therefore scoped with the 57 codes returned by
:func:`msoa_codes_by_name`, i.e. every MSOA named ``Bristol <n>``.

All of the above are MVP methodological choices, not facts in the data: see
:func:`compute_priority` for the full contract.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import pandas as pd

#: Weight of each indicator inside its index (equal MVP weighting).
INDICATOR_WEIGHT: Final[float] = 0.5

#: Constant added to every normalised indicator so that ties and constant
#: indicators still produce a non-zero, rankable score.
ALPHA: Final[float] = 0.0001

#: Default MSOA code prefix, used **only** as a fallback: that is, when
#: :func:`compute_priority` is called without an explicit ``msoa_codes`` list. It is
#: not a Bristol-only scope (see the module docstring and :func:`msoa_codes_by_name`).
DEFAULT_CITY_CODE_PREFIX: Final[str] = "E020030"

#: ONS ``msoa_name`` prefix of Bristol's own MSOAs (``Bristol 001`` ...
#: ``Bristol 057``). Passed to :func:`msoa_codes_by_name` to build the exact
#: Bristol scope handed to :func:`compute_priority` as ``msoa_codes``.
BRISTOL_NAME_PREFIX: Final[str] = "Bristol"

#: LACS climate-hazard indicators ("2°C upper" = risk-averse baseline).
RISK_INDICATORS: Final[tuple[str, ...]] = (
    "summer_days_2c_upper",
    "tropical_nights_2c_upper",
)

#: ONS demographic vulnerability indicators.
VULNERABILITY_INDICATORS: Final[tuple[str, ...]] = ("pct_65_plus", "pct_bad_health")

#: The four raw indicators, in the order they are normalised.
INDICATORS: Final[tuple[str, ...]] = RISK_INDICATORS + VULNERABILITY_INDICATORS

#: Raw indicator -> normalised column name in the returned frame.
NORMALISED_INDICATORS: Final[dict[str, str]] = {
    "summer_days_2c_upper": "norm_summer_days",
    "tropical_nights_2c_upper": "norm_tropical_nights",
    "pct_65_plus": "norm_pct_65_plus",
    "pct_bad_health": "norm_pct_bad_health",
}

#: Columns of the returned frame, in order.
OUTPUT_COLUMNS: Final[tuple[str, ...]] = (
    "code",
    "name",
    "priority_score",
    "rank",
    "climate_risk",
    "vulnerability",
    *INDICATORS,
    *NORMALISED_INDICATORS.values(),
)


def _require_columns(
    frame: pd.DataFrame, columns: tuple[str, ...], frame_name: str
) -> None:
    """Raise ``ValueError`` unless ``frame`` holds every column in ``columns``.

    Args:
        frame: Frame to validate.
        columns: Column names that must all be present.
        frame_name: Name used in the error message so the caller knows which
            input frame is at fault.

    Raises:
        ValueError: If any of ``columns`` is missing from ``frame``.
    """
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(
            f"{frame_name}: missing expected column(s) {missing}; found {list(frame.columns)}"
        )


def _filter_by_code_prefix(
    frame: pd.DataFrame, column: str, city_code_prefix: str
) -> pd.DataFrame:
    """Return the rows whose ``column`` MSOA code starts with ``city_code_prefix``.

    Args:
        frame: Frame to filter (left untouched; a copy of the matched rows is
            returned).
        column: Name of the MSOA code column, e.g. ``"code"`` or ``"msoa21cd"``.
        city_code_prefix: MSOA code prefix to keep, e.g. ``"E020030"``. An empty
            string keeps every row.

    Returns:
        A copy of the matching rows, with the original index preserved.
    """
    codes = frame[column].astype("string").fillna("")
    return frame.loc[codes.str.startswith(city_code_prefix)].copy()


def _filter_by_msoa_codes(
    frame: pd.DataFrame, column: str, msoa_codes: Sequence[str]
) -> pd.DataFrame:
    """Return the rows of ``frame`` whose ``column`` MSOA code is in ``msoa_codes``.

    Args:
        frame: Frame to filter (left untouched; a copy of the matched rows is
            returned).
        column: Name of the MSOA code column, e.g. ``"code"`` or ``"msoa21cd"``.
        msoa_codes: The MSOA codes to keep, compared as text. An empty list keeps
            no rows at all, which :func:`compute_priority` reports as an error
            rather than silently scoring nothing.

    Returns:
        A copy of the matching rows, with the original index preserved.
    """
    codes = frame[column].astype("string").fillna("")
    return frame.loc[codes.isin([str(code) for code in msoa_codes])].copy()


def _min_max_normalise(values: pd.Series) -> pd.Series:
    """Rescale ``values`` to ``[0, 1]`` with min-max normalisation.

    Args:
        values: Numeric series to rescale.

    Returns:
        ``(value - min) / (max - min)`` for every value. If the series is
        constant (``max == min``) every value is ``0.0`` instead, so a tie can
        never cause a division by zero.
    """
    minimum = values.min()
    maximum = values.max()
    if maximum == minimum:
        return pd.Series(0.0, index=values.index)
    return (values - minimum) / (maximum - minimum)


def msoa_codes_by_name(
    ons_age_df: pd.DataFrame, name_prefix: str = BRISTOL_NAME_PREFIX
) -> list[str]:
    """Return the MSOA codes of the ONS age rows whose name starts with the prefix.

    Bristol's own MSOAs are the rows named ``Bristol 001`` ... ``Bristol 057``, so
    this is how the exact Bristol scope is derived from the data rather than being
    hard-coded (the list changes whenever ONS revises MSOA boundaries). Pass the
    result to :func:`compute_priority` as ``msoa_codes``.

    Args:
        ons_age_df: Cleaned ONS age frame from :func:`ons_loader.load_ons_age`
            (needs ``msoa21cd`` and ``msoa_name``).
        name_prefix: Name prefix identifying the city's own MSOAs; defaults to
            :data:`BRISTOL_NAME_PREFIX` (``"Bristol"``).

    Returns:
        The matching MSOA codes in frame order, as plain strings -- 57 for Bristol
        in the current ONS release (the ``E020030xx`` block plus the ``E020069xx``
        codes added in the 2021 review).

    Raises:
        ValueError: If ``ons_age_df`` lacks ``msoa21cd``/``msoa_name``, or if no
            name matches the prefix (guards against a silently empty city scope).

    Example:
        Build the exact Bristol scope from the ONS file::

            codes = msoa_codes_by_name(load_ons_age("data/ons_age_msoa.csv"))
            len(codes)  # 57
    """
    _require_columns(ons_age_df, ("msoa21cd", "msoa_name"), "ons_age_df")

    names = ons_age_df["msoa_name"].astype("string").fillna("")
    matched = ons_age_df.loc[names.str.startswith(name_prefix), "msoa21cd"]
    if matched.empty:
        raise ValueError(f"ons_age_df: no MSOA name starts with {name_prefix!r}")
    return [str(code) for code in matched]


def compute_priority(
    lacs_df: pd.DataFrame,
    ons_age_df: pd.DataFrame,
    ons_health_df: pd.DataFrame,
    msoa_codes: Sequence[str] | None = None,
    city_code_prefix: str = DEFAULT_CITY_CODE_PREFIX,
) -> pd.DataFrame:
    """Rank a city's MSOAs by combined climate risk and vulnerability.

    Methodology:
        * **Select the city**: exactly the MSOAs in ``msoa_codes`` when that list is
          supplied (exact, and the recommended way), otherwise every MSOA whose code
          starts with ``city_code_prefix``. ``lacs_df`` is matched on ``code`` and
          both ONS frames on ``msoa21cd``, so normalisation and scoring are relative
          to the city, not to the UK.
        * **Merge** on the MSOA **value** (LACS ``code`` == ONS ``msoa21cd``):
          ``lacs_df`` + ``ons_age_df``, then + ``ons_health_df``. The join is 1:1
          and needs no crosswalk or aggregation.
        * **Indicators**: the risk-averse 2 °C upper baseline
          (``summer_days_2c_upper``, ``tropical_nights_2c_upper``) plus the ONS
          ``pct_65_plus`` and ``pct_bad_health``.
        * **Min-max normalise** each indicator across the filtered MSOAs:
          ``(value - min) / (max - min)``; when ``max == min`` the value is ``0.0``.
        * **ALPHA offset**: :data:`ALPHA` (``0.0001``) is added to all four
          normalised indicators, so a tie (or a single-MSOA city) still gives a
          non-zero, rankable score instead of zero.
        * **Composite indices**, with equal 0.5 weights inside each index::

              climate_risk  = 0.5 * norm_summer_days + 0.5 * norm_tropical_nights
              vulnerability = 0.5 * norm_pct_65_plus  + 0.5 * norm_pct_bad_health

        * **Score** the product ``priority_score = climate_risk * vulnerability``,
          sort descending, then number the rows from 1 (``rank`` 1 = act here
          first).

    Args:
        lacs_df: Cleaned LACS frame from :func:`lacs_loader.load_lacs`, holding
            ``code``, ``name``, ``summer_days_2c_upper`` and
            ``tropical_nights_2c_upper`` -- i.e. the caller combines the Summer
            Days and Tropical Nights files into one frame.
        ons_age_df: Cleaned ONS age frame from :func:`ons_loader.load_ons_age`
            (``msoa21cd``, ``pct_65_plus``).
        ons_health_df: Cleaned ONS health frame from
            :func:`ons_loader.load_ons_health` (``msoa21cd``, ``pct_bad_health``).
        msoa_codes: Explicit MSOA codes to score, e.g. the 57 codes returned by
            ``msoa_codes_by_name(ons_age_df)`` for Bristol. When supplied, all three
            frames are filtered to exactly these codes and ``city_code_prefix`` is
            ignored; when ``None`` (the default) selection falls back to the prefix.
            Codes are compared as text, and an empty list selects nothing and
            therefore raises :class:`ValueError`.
        city_code_prefix: MSOA code prefix identifying the city, used **only** when
            ``msoa_codes`` is ``None``. Defaults to
            :data:`DEFAULT_CITY_CODE_PREFIX` (``"E020030"``), which is not a
            Bristol-only scope -- see the module docstring and
            :func:`msoa_codes_by_name`. The inputs are never modified.

    Returns:
        One row per scored MSOA, sorted by ``priority_score`` descending, with the
        columns ``code``, ``name``, ``priority_score``, ``rank`` (1 = highest
        priority), ``climate_risk``, ``vulnerability``, the four raw indicators and
        the four normalised indicators (``norm_summer_days``,
        ``norm_tropical_nights``, ``norm_pct_65_plus``, ``norm_pct_bad_health``,
        each offset by :data:`ALPHA`). Values are unrounded; round for display.

    Raises:
        ValueError: If an input frame is missing a required column, or if
            filtering on ``city_code_prefix`` leaves an input frame empty (a
            mistyped prefix should fail loudly rather than return an empty
            ranking).
        pandas.errors.MergeError: If an input repeats an MSOA code. The join is
            1:1 by design, so duplicates would double-count an area.

    Note:
        The 0.5 weights and the multiplicative (rather than additive) combination
        are documented MVP choices: changing them changes the ranking.

    Note:
        ``city_code_prefix`` is a plain string prefix and does **not** select Bristol
        alone in the current data: ``"E020030"`` matches 95 MSOAs -- 49 named
        ``Bristol <n>`` plus MSOAs of Bath and North East Somerset, North Somerset
        and South Gloucestershire -- while 8 Bristol MSOAs carry newer
        ``E020069xx`` codes and are excluded. Prefer ``msoa_codes`` with the list from
        :func:`msoa_codes_by_name` (57 codes) for anything Bristol-specific.

    Note:
        The merges are inner joins, so an MSOA that is absent from any one input
        frame is dropped from the result. Compare ``len(result)`` with
        ``len(msoa_codes)`` when complete coverage matters.

    Example:
        From the four raw files::

            from lacs_loader import load_lacs
            from ons_loader import load_ons_age, load_ons_health
            from prioritisation import compute_priority, msoa_codes_by_name

            summer = load_lacs("data/summer_days_uk.csv")
            tropical = load_lacs("data/tropical_nights_uk.csv")
            lacs_df = summer[["code", "name", "summer_days_2c_upper"]].merge(
                tropical[["code", "tropical_nights_2c_upper"]],
                on="code",
                how="inner",
                validate="one_to_one",
            )

            age = load_ons_age("data/ons_age_msoa.csv")
            health = load_ons_health("data/ons_health_msoa.csv")

            # Bristol = its 57 MSOAs ("Bristol <n>"), not the E020030 prefix.
            bristol_codes = msoa_codes_by_name(age)
            ranking = compute_priority(lacs_df, age, health, msoa_codes=bristol_codes)
            print(ranking.head(10)[["rank", "code", "name", "priority_score"]])
    """
    _require_columns(lacs_df, ("code", "name", *RISK_INDICATORS), "lacs_df")
    _require_columns(ons_age_df, ("msoa21cd", "pct_65_plus"), "ons_age_df")
    _require_columns(ons_health_df, ("msoa21cd", "pct_bad_health"), "ons_health_df")

    if msoa_codes is None:
        selector = f"a code starting with {city_code_prefix!r}"
        lacs_city = _filter_by_code_prefix(lacs_df, "code", city_code_prefix)
        age_city = _filter_by_code_prefix(ons_age_df, "msoa21cd", city_code_prefix)
        health_city = _filter_by_code_prefix(ons_health_df, "msoa21cd", city_code_prefix)
    else:
        wanted = [str(code) for code in msoa_codes]
        selector = f"one of the {len(wanted)} supplied MSOA code(s)"
        lacs_city = _filter_by_msoa_codes(lacs_df, "code", wanted)
        age_city = _filter_by_msoa_codes(ons_age_df, "msoa21cd", wanted)
        health_city = _filter_by_msoa_codes(ons_health_df, "msoa21cd", wanted)

    for frame_name, frame in (
        ("lacs_df", lacs_city),
        ("ons_age_df", age_city),
        ("ons_health_df", health_city),
    ):
        if frame.empty:
            raise ValueError(f"{frame_name}: no rows with {selector}")

    # Merge on the MSOA value (LACS ``code`` == ONS ``msoa21cd``). Only the columns
    # needed for scoring are carried over, which keeps the merged frame free of
    # suffixed duplicates such as ``msoa_name_x`` / ``total_pop_y``; the duplicate
    # key is dropped as soon as it has done its job.
    merged = lacs_city[["code", "name", *RISK_INDICATORS]].merge(
        age_city[["msoa21cd", "pct_65_plus"]],
        left_on="code",
        right_on="msoa21cd",
        how="inner",
        validate="one_to_one",
    ).drop(columns="msoa21cd")
    merged = merged.merge(
        health_city[["msoa21cd", "pct_bad_health"]],
        left_on="code",
        right_on="msoa21cd",
        how="inner",
        validate="one_to_one",
    ).drop(columns="msoa21cd")

    for indicator in INDICATORS:
        merged[NORMALISED_INDICATORS[indicator]] = (
            _min_max_normalise(merged[indicator]) + ALPHA
        )

    merged["climate_risk"] = INDICATOR_WEIGHT * (
        merged["norm_summer_days"] + merged["norm_tropical_nights"]
    )
    merged["vulnerability"] = INDICATOR_WEIGHT * (
        merged["norm_pct_65_plus"] + merged["norm_pct_bad_health"]
    )
    merged["priority_score"] = merged["climate_risk"] * merged["vulnerability"]

    # ``kind="stable"`` keeps the row order deterministic when scores tie.
    ranked = merged.sort_values("priority_score", ascending=False, kind="stable")
    ranked = ranked.reset_index(drop=True)
    ranked["rank"] = range(1, len(ranked) + 1)
    return ranked[list(OUTPUT_COLUMNS)]

