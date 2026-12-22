"""Urban Climate Analytics for Bristol -- Streamlit decision-support app.

Run it with::

    streamlit run app.py

What it does
------------
Ranks Bristol's 57 MSOAs by climate action priority, combining Met Office LACS
climate projections with ONS demographic vulnerability:

    priority_score = climate_risk * vulnerability

* ``climate_risk``  = 0.5 * norm(summer_days_2c_upper) + 0.5 * norm(tropical_nights_2c_upper)
* ``vulnerability`` = 0.5 * norm(pct_65_plus) + 0.5 * norm(pct_bad_health)

Every indicator is min-max normalised across Bristol's 57 MSOAs (so scores are
relative to Bristol, not to the UK) and offset by ``ALPHA`` (0.0001). See
``prioritisation.py`` for the full methodology.

Pages
-----
1. **Ranked list** -- all 57 Bristol MSOAs sorted by ``priority_score``, with a
   slider filtering by minimum score.
2. **Map** -- Folium choropleth of the same areas, red = highest priority and
   green = lowest, with MSOA name / priority score tooltips.
3. **Justification** -- pick an MSOA and read a generated explanation of why it
   ranks where it does.

Data
----
Read from ``app_data/`` through the project loaders (committed runtime inputs):

* ``summer_days_uk.csv``, ``tropical_nights_uk.csv`` -> ``lacs_loader.load_lacs``
* ``ons_age_msoa.csv`` -> ``ons_loader.load_ons_age``
* ``ons_health_msoa.csv`` -> ``ons_loader.load_ons_health``

The Bristol scope is the explicit list of 57 MSOA codes built by
``prioritisation.msoa_codes_by_name`` (every MSOA named ``Bristol <n>``), not the
``E020030`` prefix, which also matches MSOAs of Bath and North East Somerset,
North Somerset and South Gloucestershire -- see AGENTS.md.

Map boundaries
--------------
Page 2 needs MSOA polygons. Put a GeoJSON at ``app_data/msoa_boundaries_4326.geojson``
whose features carry an MSOA code property (``MSOA21CD``, ``CODE``, ...) or an
MSOA name property (``MSOA21NM``, ``NAME``, ...) for Bristol's MSOAs; the common
spellings are detected automatically and features outside Bristol are ignored, so
a national boundary file works too. Without that file the page shows the ranking
as a bar chart and explains what is missing.

Dependencies
------------
pandas, streamlit, folium (and ``branca``, which folium ships with). The map is
embedded with ``streamlit.components.v1.html`` rather than ``streamlit-folium``,
because the project allows no dependencies beyond the agreed list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

import folium
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from branca.colormap import LinearColormap

from src.lacs_loader import load_lacs
from src.ons_loader import load_ons_age, load_ons_health
from src.prioritisation import compute_priority, msoa_codes_by_name

#: Runtime data directory: committed small inputs for the deployed app (raw
#: downloads stay in ``data/`` and are git-ignored; see AGENTS.md).
DATA_DIR: Final[Path] = Path(__file__).resolve().parent / "app_data"
SUMMER_DAYS_CSV: Final[Path] = DATA_DIR / "summer_days_uk.csv"
TROPICAL_NIGHTS_CSV: Final[Path] = DATA_DIR / "tropical_nights_uk.csv"
ONS_AGE_CSV: Final[Path] = DATA_DIR / "ons_age_msoa.csv"
ONS_HEALTH_CSV: Final[Path] = DATA_DIR / "ons_health_msoa.csv"

#: Optional MSOA boundary GeoJSON that drives page 2.
BOUNDARIES_PATH: Final[Path] = DATA_DIR / "msoa_boundaries_4326.geojson"

#: Candidate GeoJSON property names holding the MSOA code, most likely first.
BOUNDARY_CODE_KEYS: Final[tuple[str, ...]] = (
    "MSOA21CD",
    "msoa21cd",
    "MSOA11CD",
    "CODE",
    "code",
    "MSOA_CODE",
)
#: Candidate GeoJSON property names holding the MSOA name, most likely first.
BOUNDARY_NAME_KEYS: Final[tuple[str, ...]] = (
    "MSOA21NM",
    "msoa21nm",
    "MSOA11NM",
    "NAME",
    "name",
    "MSOA_NAME",
)

#: Bristol city centre: the map's initial view.
BRISTOL_CENTRE: Final[tuple[float, float]] = (51.4545, -2.5879)
MAP_ZOOM_START: Final[int] = 11
MAP_HEIGHT_PX: Final[int] = 620

#: Colour ramp for the choropleth: green (lowest priority) -> red (highest).
PRIORITY_COLOURS: Final[tuple[str, ...]] = (
    "#1a9850",
    "#a6d96a",
    "#ffffbf",
    "#fdae61",
    "#d73027",
)

#: Index bands for the justification wording: below/above these cut-offs on [0, 1].
BAND_THRESHOLDS: Final[tuple[float, float]] = (0.33, 0.66)

#: Columns shown in the ranked table (page 1).
TABLE_COLUMNS: Final[tuple[str, ...]] = (
    "rank",
    "name",
    "priority_score",
    "climate_risk",
    "vulnerability",
)

#: Raw indicator columns surfaced on page 3.
RAW_COLUMNS: Final[tuple[str, ...]] = (
    "summer_days_2c_upper",
    "tropical_nights_2c_upper",
    "pct_65_plus",
    "pct_bad_health",
)

#: Page names, used for the page selector.
PAGE_RANKED: Final[str] = "Ranked list"
PAGE_MAP: Final[str] = "Map"
PAGE_JUSTIFICATION: Final[str] = "Justification"
PAGE_NAMES: Final[tuple[str, ...]] = (PAGE_RANKED, PAGE_MAP, PAGE_JUSTIFICATION)


@st.cache_data(show_spinner="Loading LACS climate and ONS vulnerability data ...")
def load_bristol_ranking() -> pd.DataFrame:
    """Load the four raw CSVs and return Bristol's MSOAs ranked by priority.

    Combines the two LACS measures into one frame (they share a 1:1 ``code``), joins
    them to the ONS age and health indicators inside
    :func:`prioritisation.compute_priority`, and scopes the result to Bristol using
    the explicit 57 MSOA codes from :func:`prioritisation.msoa_codes_by_name`.

    Returns:
        The ranked Bristol frame: ``code``, ``name``, ``priority_score``, ``rank``
        (1 = highest priority), ``climate_risk``, ``vulnerability``, the four raw
        indicators and the four ``norm_*`` indicators.

    Raises:
        FileNotFoundError: If any of the four expected CSVs is missing from ``data/``.
        ValueError: If the ONS age file contains no MSOA named ``Bristol <n>``.
    """
    missing = [
        path
        for path in (SUMMER_DAYS_CSV, TROPICAL_NIGHTS_CSV, ONS_AGE_CSV, ONS_HEALTH_CSV)
        if not path.exists()
    ]
    if missing:
        raise FileNotFoundError(
            "missing data file(s) "
            + ", ".join(path.name for path in missing)
            + f"; expected them in {DATA_DIR}"
        )

    summer = load_lacs(str(SUMMER_DAYS_CSV))
    tropical = load_lacs(str(TROPICAL_NIGHTS_CSV))
    lacs_df = summer[["code", "name", "summer_days_2c_upper"]].merge(
        tropical[["code", "tropical_nights_2c_upper"]],
        on="code",
        how="inner",
        validate="one_to_one",
    )

    ons_age_df = load_ons_age(str(ONS_AGE_CSV))
    ons_health_df = load_ons_health(str(ONS_HEALTH_CSV))

    bristol_codes = msoa_codes_by_name(ons_age_df)
    return compute_priority(
        lacs_df, ons_age_df, ons_health_df, msoa_codes=bristol_codes
    )


@st.cache_data(show_spinner=False)
def load_boundaries(path: str) -> dict[str, Any] | None:
    """Read the MSOA boundary GeoJSON, or return ``None`` when it does not exist.

    Args:
        path: Path to the GeoJSON file, normally :data:`BOUNDARIES_PATH`.

    Returns:
        The parsed ``FeatureCollection``, or ``None`` if ``path`` does not exist.

    Raises:
        ValueError: If the file exists but is not a non-empty GeoJSON
            ``FeatureCollection``.
    """
    boundary_path = Path(path)
    if not boundary_path.exists():
        return None

    with boundary_path.open(encoding="utf-8") as handle:
        boundaries = json.load(handle)

    if boundaries.get("type") != "FeatureCollection" or not boundaries.get("features"):
        raise ValueError(
            f"{boundary_path.name}: expected a GeoJSON FeatureCollection with features"
        )
    return boundaries


def _detect_property(properties: dict[str, Any], candidates: tuple[str, ...]) -> str | None:
    """Return the first candidate key present in ``properties``, else ``None``.

    Args:
        properties: GeoJSON feature properties.
        candidates: Property names to try, most likely first.

    Returns:
        The matching property name, or ``None`` when none of them is present.
    """
    return next((key for key in candidates if key in properties), None)


def _attach_scores(
    boundaries: dict[str, Any], ranking: pd.DataFrame
) -> tuple[dict[str, Any], int]:
    """Attach ``msoa_name`` / ``priority_score`` properties to the boundary features.

    Features are matched to the ranking by MSOA code first (``MSOA21CD``, ``CODE``,
    ...) and by MSOA name second (``MSOA21NM``, ``NAME``, ...), so either boundary
    flavour works. Features outside Bristol's 57 MSOAs are dropped, which keeps a
    national boundary file usable.

    Args:
        boundaries: Raw GeoJSON ``FeatureCollection`` of MSOA polygons.
        ranking: Bristol ranking from :func:`load_bristol_ranking`.

    Returns:
        ``(enriched_feature_collection, matched_feature_count)``. The enriched
        properties are ``msoa_name``, ``priority_score`` (float, used for colouring),
        ``score_display`` (3 dp string, for tooltips) and ``rank``.
    """
    # Dictionaries keep every column available on the matched row (``set_index``
    # would drop the key column, so ``row["name"]`` would fail for name matches).
    code_rows = {row["code"]: row for _, row in ranking.iterrows()}
    name_rows = {row["name"]: row for _, row in ranking.iterrows()}

    features: list[dict[str, Any]] = []
    matched = 0
    for feature in boundaries.get("features", []):
        properties = feature.get("properties") or {}
        code_key = _detect_property(properties, BOUNDARY_CODE_KEYS)
        name_key = _detect_property(properties, BOUNDARY_NAME_KEYS)
        code = str(properties[code_key]) if code_key else None
        name = str(properties[name_key]) if name_key else None

        row = code_rows.get(code) if code is not None else None
        if row is None and name is not None:
            row = name_rows.get(name)
        if row is None:
            continue

        matched += 1
        enriched = dict(feature)
        enriched["properties"] = {
            "msoa_name": str(row["name"]),
            "priority_score": float(row["priority_score"]),
            "score_display": f"{row['priority_score']:.3f}",
            "rank": int(row["rank"]),
        }
        features.append(enriched)

    return {"type": "FeatureCollection", "features": features}, matched


def build_priority_map(ranking: pd.DataFrame, boundaries: dict[str, Any]) -> folium.Map:
    """Build the Folium choropleth of Bristol MSOAs coloured by ``priority_score``.

    Args:
        ranking: Bristol ranking from :func:`load_bristol_ranking`.
        boundaries: Raw GeoJSON ``FeatureCollection`` of MSOA polygons.

    Returns:
        A :class:`folium.Map` centred on Bristol with one polygon per MSOA, coloured
        from green (lowest ``priority_score``) to red (highest), a colour-bar legend
        and sticky tooltips carrying the MSOA name, priority score and rank.

    Raises:
        ValueError: If no boundary feature matches a Bristol MSOA code or name, which
            normally means the file's code property uses an unsupported spelling.
    """
    enriched, matched = _attach_scores(boundaries, ranking)
    if matched == 0:
        raise ValueError(
            "no boundary feature matched a Bristol MSOA by code "
            f"({', '.join(BOUNDARY_CODE_KEYS[:3])}) or by name "
            f"({', '.join(BOUNDARY_NAME_KEYS[:3])})"
        )

    colormap = LinearColormap(
        colors=list(PRIORITY_COLOURS),
        vmin=float(ranking["priority_score"].min()),
        vmax=float(ranking["priority_score"].max()),
        caption="priority_score: green = lowest priority, red = highest",
    )

    priority_map = folium.Map(
        location=BRISTOL_CENTRE,
        zoom_start=MAP_ZOOM_START,
        tiles="OpenStreetMap",
        control_scale=True,
    )
    folium.GeoJson(
        enriched,
        name=f"Bristol MSOAs matched ({matched})",
        style_function=lambda feature: {
            "fillColor": colormap(feature["properties"]["priority_score"]),
            "color": "#4d4d4d",
            "weight": 0.6,
            "fillOpacity": 0.78,
        },
        highlight_function=lambda feature: {
            "color": "#000000",
            "weight": 2.0,
            "fillOpacity": 0.95,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["msoa_name", "score_display", "rank"],
            aliases=["MSOA", "Priority score", "Rank"],
            localize=True,
            sticky=True,
        ),
    ).add_to(priority_map)
    colormap.add_to(priority_map)
    folium.LayerControl(collapsed=True).add_to(priority_map)
    return priority_map


def _band(value: float) -> str:
    """Return ``"low"``, ``"moderate"`` or ``"high"`` for an index value on ``[0, 1]``.

    Args:
        value: A composite index (``climate_risk`` or ``vulnerability``).

    Returns:
        The band name, using the cut-offs in :data:`BAND_THRESHOLDS`.
    """
    low_cut, high_cut = BAND_THRESHOLDS
    if value >= high_cut:
        return "high"
    if value >= low_cut:
        return "moderate"
    return "low"


def _ordinal(number: int) -> str:
    """Return ``number`` with an English ordinal suffix, e.g. ``3`` -> ``"3rd"``.

    Args:
        number: A positive integer.

    Returns:
        The ordinal string, handling the 11th-13th exceptions.
    """
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _position_phrase(ranking: pd.DataFrame, column: str, value: float) -> str:
    """Describe where ``value`` sits in ``column`` across the city.

    Args:
        ranking: Bristol ranking, used as the comparison population.
        column: Indicator column to rank against, e.g. ``"summer_days_2c_upper"``.
        value: The single MSOA's value for that column.

    Returns:
        A phrase such as ``"the highest in Bristol"`` or
        ``"the 12th highest of 57 Bristol MSOAs"`` (ties share a position).
    """
    position = int((ranking[column] > value).sum()) + 1
    if position == 1:
        return "the highest in Bristol"
    return f"the {_ordinal(position)} highest of {len(ranking)} Bristol MSOAs"


def build_justification(row: pd.Series, ranking: pd.DataFrame) -> str:
    """Generate the plain-English justification text for one MSOA.

    The text is assembled from the ranking itself -- no hand-written copy per area --
    so it stays correct when the underlying LACS or ONS data are refreshed.

    Args:
        row: One row of the Bristol ranking. Needs ``name``, ``rank``,
            ``priority_score``, ``climate_risk``, ``vulnerability`` and the four raw
            indicator columns.
        ranking: The full Bristol ranking, used for city-relative comparisons.

    Returns:
        A four-paragraph markdown string: the headline rank and score, the
        climate-risk and vulnerability bands with their raw values, how the MSOA
        compares with the rest of Bristol, and the action implied by its rank.
    """
    total = len(ranking)
    rank = int(row["rank"])
    name = str(row["name"])
    score = float(row["priority_score"])
    climate_risk = float(row["climate_risk"])
    vulnerability = float(row["vulnerability"])
    summer_days = float(row["summer_days_2c_upper"])
    tropical_nights = float(row["tropical_nights_2c_upper"])
    pct_65_plus = float(row["pct_65_plus"])
    pct_bad_health = float(row["pct_bad_health"])

    risk_band = _band(climate_risk)
    vulnerability_band = _band(vulnerability)
    summer_phrase = _position_phrase(ranking, "summer_days_2c_upper", summer_days)
    tropical_phrase = _position_phrase(ranking, "tropical_nights_2c_upper", tropical_nights)
    age_phrase = _position_phrase(ranking, "pct_65_plus", pct_65_plus)
    health_phrase = _position_phrase(ranking, "pct_bad_health", pct_bad_health)

    median_vulnerability = float(ranking["vulnerability"].median())
    comparison_word = (
        "above" if vulnerability > median_vulnerability else "at or below"
    )
    share = rank / total
    driver = (
        "heat exposure is its dominant risk"
        if climate_risk >= vulnerability
        else "residents' vulnerability to heat is its dominant risk"
    )

    if rank <= 5:
        action = (
            "It belongs in the first tranche of action: pair heat-exposure measures "
            "(street trees, shading, cool refuges, reflective surfaces) with support "
            "for older residents and residents in poor health."
        )
    elif share <= 0.25:
        action = (
            "That places it in the top quarter of the city, so it belongs in the second "
            "tranche, behind the highest-scoring MSOAs."
        )
    else:
        action = (
            "That places it below the top quarter of the city: treat it as "
            "monitor-and-revisit territory unless local knowledge says otherwise."
        )

    return "\n\n".join(
        (
            f"**{name}** ranks **{rank} of {total}** Bristol MSOAs "
            f"(priority score {score:.3f}), combining a climate-risk index of "
            f"{climate_risk:.2f} with a vulnerability index of {vulnerability:.2f}.",
            f"{name} has **{risk_band} climate risk** — {summer_days:.0f} summer days at "
            f"2 °C ({summer_phrase}) and {tropical_nights:.0f} tropical nights "
            f"({tropical_phrase}) — and **{vulnerability_band} vulnerability** "
            f"({pct_65_plus:.1f}% aged 65+, {pct_bad_health:.1f}% in bad or very bad "
            f"health).",
            f"Within Bristol its 65+ share is {age_phrase} and its bad-health share is "
            f"{health_phrase}; its vulnerability index therefore sits {comparison_word} "
            f"the city median of {median_vulnerability:.2f}. Taken together, {driver}.",
            action,
        )
    )


def render_ranked_list(ranking: pd.DataFrame) -> None:
    """Page 1: the ranked table of all Bristol MSOAs with a minimum-score slider.

    Args:
        ranking: Bristol ranking from :func:`load_bristol_ranking`.
    """
    st.subheader("Ranked list")
    st.caption(
        f"All {len(ranking)} Bristol MSOAs, highest priority first. "
        "priority_score = climate_risk × vulnerability (LACS 2 °C upper scenario)."
    )

    floor = float(ranking["priority_score"].min())
    ceiling = float(ranking["priority_score"].max())
    if ceiling > floor:
        minimum = st.slider(
            "Minimum priority score",
            min_value=floor,
            max_value=ceiling,
            value=floor,
            step=(ceiling - floor) / 100,
            format="%.4f",
        )
    else:
        minimum = floor
        st.info("Every MSOA has the same priority score, so the filter is disabled.")

    table = ranking.loc[ranking["priority_score"] >= minimum, list(TABLE_COLUMNS)].copy()
    table = table.round({"priority_score": 4, "climate_risk": 4, "vulnerability": 4})

    st.write(f"Showing **{len(table)}** of {len(ranking)} MSOAs (score ≥ {minimum:.4f}).")
    st.dataframe(table, hide_index=True)
    st.download_button(
        "Download this view as CSV",
        data=table.to_csv(index=False).encode("utf-8"),
        file_name="bristol_priority_ranking.csv",
        mime="text/csv",
    )


def render_map(ranking: pd.DataFrame) -> None:
    """Page 2: the Folium choropleth, or a bar-chart fallback when polygons are absent.

    Args:
        ranking: Bristol ranking from :func:`load_bristol_ranking`.
    """
    st.subheader("Map")
    st.caption(
        "MSOAs coloured by priority_score: red = highest priority, green = lowest. "
        "Hover a polygon for its name, priority score and rank."
    )

    try:
        boundaries = load_boundaries(str(BOUNDARIES_PATH))
    except ValueError as error:
        st.error(str(error))
        return

    if boundaries is None:
        st.warning(
            f"No MSOA boundaries found at `{DATA_DIR.name}/{BOUNDARIES_PATH.name}`. This page needs "
            "MSOAs as polygons: add a GeoJSON whose features carry an MSOA code property "
            "(`MSOA21CD`, `CODE`, ...) or a name property (`MSOA21NM`, `NAME`, ...). "
            "National coverage is fine -- features outside Bristol are ignored."
        )
        st.caption("Until then, here are the 15 highest-priority MSOAs.")
        st.bar_chart(ranking.head(15).set_index("name")["priority_score"])
        return

    try:
        priority_map = build_priority_map(ranking, boundaries)
    except ValueError as error:
        st.error(f"Could not draw the map: {error}")
        return

    # ``_repr_html_`` embeds the standalone folium map without streamlit-folium,
    # which the project's dependency rules do not allow.
    components.html(priority_map._repr_html_(), height=MAP_HEIGHT_PX, scrolling=False)
    st.caption(f"Boundaries: `{DATA_DIR.name}/{BOUNDARIES_PATH.name}`.")


def render_justification(ranking: pd.DataFrame) -> None:
    """Page 3: pick an MSOA and read its generated justification text.

    Args:
        ranking: Bristol ranking from :func:`load_bristol_ranking`.
    """
    st.subheader("Justification")
    st.caption(
        "Pick an area to see why it ranks where it does. The text is generated from "
        "the same scores as the other pages, so it refreshes with the data."
    )

    sort_by_name = st.checkbox("Sort the list by name instead of priority")
    ordered = ranking.sort_values("name") if sort_by_name else ranking
    labels = {
        row["code"]: f"{row['name']} — rank {int(row['rank'])}"
        for _, row in ordered.iterrows()
    }
    code = st.selectbox("Bristol MSOA", options=list(labels), format_func=labels.get)
    row = ranking.loc[ranking["code"] == code].iloc[0]

    left, middle, right = st.columns(3)
    left.metric(
        "Priority score",
        f"{float(row['priority_score']):.3f}",
        f"rank {int(row['rank'])} of {len(ranking)}",
        delta_color="off",
    )
    middle.metric(
        "Climate risk",
        f"{float(row['climate_risk']):.2f}",
        f"{_band(float(row['climate_risk']))} band",
        delta_color="off",
    )
    right.metric(
        "Vulnerability",
        f"{float(row['vulnerability']):.2f}",
        f"{_band(float(row['vulnerability']))} band",
        delta_color="off",
    )

    st.markdown(build_justification(row, ranking))

    with st.expander("Raw indicators and normalised values behind this score"):
        details = row[list(RAW_COLUMNS)].to_frame("raw value")
        details["normalised"] = [
            float(row[normalised])
            for normalised in (
                "norm_summer_days",
                "norm_tropical_nights",
                "norm_pct_65_plus",
                "norm_pct_bad_health",
            )
        ]
        st.dataframe(details.round(4))


def render_sidebar(ranking: pd.DataFrame) -> None:
    """Draw the product name, one-line description and provenance notes.

    Args:
        ranking: Bristol ranking from :func:`load_bristol_ranking`.
    """
    with st.sidebar:
        st.title("Urban Climate Analytics")
        st.caption(
            "Which parts of Bristol should act first on climate? Ranking MSOAs by "
            "climate risk × demographic vulnerability."
        )
        st.divider()
        st.metric("Bristol MSOAs scored", len(ranking))
        st.caption(
            f"priority_score range: {float(ranking['priority_score'].min()):.3f} – "
            f"{float(ranking['priority_score'].max()):.3f}"
        )
        st.divider()
        st.caption(
            "Method: LACS 2 °C upper scenario, min-max normalised across Bristol, equal "
            "0.5 weights per index, ALPHA offset, multiplied into one score."
        )
        st.caption("Sources: Met Office LACS (climate) and ONS Census 2021 (vulnerability).")
        st.caption(
            f"Scope: the {len(ranking)} explicit Bristol MSOA codes, not the E020030 prefix."
        )


def main() -> None:
    """Configure the page, load the Bristol ranking once, then route to a page."""
    st.set_page_config(
        page_title="Urban Climate Analytics — Bristol",
        page_icon="🌡",
        layout="wide",
    )

    try:
        ranking = load_bristol_ranking()
    except (FileNotFoundError, ValueError) as error:
        st.error(f"Could not build the Bristol ranking: {error}")
        st.stop()

    render_sidebar(ranking)

    st.title("Climate action priority — Bristol")
    st.caption(
        "Decision-support tool for Bristol City Council: MSOAs ranked by combined "
        "climate risk and demographic vulnerability."
    )

    page = st.radio("Page", PAGE_NAMES, horizontal=True, label_visibility="collapsed")
    if page == PAGE_RANKED:
        render_ranked_list(ranking)
    elif page == PAGE_MAP:
        render_map(ranking)
    else:
        render_justification(ranking)


if __name__ == "__main__":
    main()





