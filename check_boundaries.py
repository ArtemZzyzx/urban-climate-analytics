"""Diagnostic for ``data/msoa_boundaries.geojson``: is it suitable for the Bristol map?

Standalone, read-only checker. It prints nine diagnostics to stdout and never
writes files and never mutates any other module's data:

1. file size (KB);
2. JSON parse, ``type == "FeatureCollection"`` and feature count;
3. property keys of the first five features;
4. geopandas row count and CRS (warns unless EPSG:4326, which Folium needs);
5. the detected MSOA code column (``msoa21cd``, ``MSOA21CD``, ``msoa11cd``,
   ``code``, ``msoa_code``); stops if none is found;
6. how many of Bristol's MSOA codes appear in the file, and which are missing;
7. the ``total_bounds`` bounding box, checked against Bristol's expected extent;
8. counts of null, empty and invalid geometries.

The Bristol code list is deliberately **not** hardcoded: it comes from the
project's canonical :func:`prioritisation.msoa_codes_by_name` (the same 57 codes
``app.py`` scores), so this checker can never drift from the rest of the product.

Run with::

    python check_boundaries.py

Dependency note: steps 4, 7 and 8 need ``geopandas``. ``pip`` is not used in this
project (it breaks the numpy/pandas binaries); if geopandas is missing the
checker prints the exact conda command and still runs the JSON-only steps.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from ons_loader import load_ons_age
from prioritisation import msoa_codes_by_name

#: Raw data directory (files are git-ignored; see AGENTS.md).
DATA_DIR: Final[Path] = Path(__file__).resolve().parent / "data"
#: The boundary file under test.
BOUNDARIES_PATH: Final[Path] = DATA_DIR / "msoa_boundaries.geojson"
#: ONS age file that defines Bristol's MSOAs; source of the canonical code list.
ONS_AGE_CSV: Final[Path] = DATA_DIR / "ons_age_msoa.csv"

#: GeoJSON property names that may hold the MSOA code, most likely first.
CODE_COLUMN_CANDIDATES: Final[tuple[str, ...]] = (
    "msoa21cd",
    "MSOA21CD",
    "msoa11cd",
    "code",
    "msoa_code",
)

#: Expected (min, max) extent of Bristol for a longitude-window sanity check.
EXPECTED_LON: Final[tuple[float, float]] = (-2.75, -2.45)
#: Expected (min, max) extent of Bristol for a latitude-window sanity check.
EXPECTED_LAT: Final[tuple[float, float]] = (51.35, 51.60)

#: Bristol has 57 MSOAs in the 2021 release (``Bristol 001`` ... ``Bristol 057``).
EXPECTED_BRISTOL_MSOAS: Final[int] = 57

#: Project-wide dependency policy: conda only, never pip.
CONDA_INSTALL_HINT: Final[str] = "conda install -c conda-forge geopandas"

try:
    import geopandas as gpd
except ImportError:  # exercised only when geopandas is not installed
    gpd = None  # type: ignore[assignment]


def _print_header(step: str, title: str) -> None:
    """Print a numbered section header for the diagnostic output."""
    print(f"\n{step} {title}")
    print("-" * 72)


def report_file_size() -> None:
    """1. Print the boundary file's path and size in KB."""
    _print_header("1.", "File size")
    size_kb = BOUNDARIES_PATH.stat().st_size / 1024
    print(f"   path: {BOUNDARIES_PATH}")
    print(f"   size: {size_kb:,.1f} KB")


def load_geojson() -> dict[str, Any]:
    """2. Parse the file as JSON and confirm it is a FeatureCollection."""
    _print_header("2.", "JSON parse")
    with BOUNDARIES_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)

    geo_type = data.get("type")
    print(f"   top-level type: {geo_type!r}")
    assert geo_type == "FeatureCollection", (
        f"expected a FeatureCollection, got {geo_type!r}"
    )

    features = data.get("features", [])
    print(f"   features: {len(features)}")
    return data


def report_property_keys(features: list[dict[str, Any]]) -> None:
    """3. Print each of the first five features' property keys."""
    _print_header("3.", "Property keys (first 5 features)")
    for index, feature in enumerate(features[:5]):
        print(f"   feature[{index}]: {list(feature.get('properties', {}))}")


def report_geopandas() -> Any:
    """4. Load with geopandas; print row count and CRS, warning if not EPSG:4326."""
    _print_header("4.", "geopandas load (rows + CRS)")
    if gpd is None:
        print("   geopandas is NOT installed; skipping geometry diagnostics.")
        print(f"   install it with conda (never pip): {CONDA_INSTALL_HINT}")
        return None

    frame = gpd.read_file(BOUNDARIES_PATH)
    print(f"   rows: {len(frame)}")
    print(f"   crs:  {frame.crs}")

    epsg = frame.crs.to_epsg() if frame.crs is not None else None
    if epsg != 4326:
        print(f"   WARNING: CRS is not EPSG:4326 (got {epsg!r}); Folium needs 4326.")
    else:
        print("   OK: CRS is EPSG:4326 (Folium-compatible).")
    return frame


def detect_code_column(features: list[dict[str, Any]]) -> str | None:
    """5. Detect which property holds the MSOA code; ``None`` means STOP.

    Matching is case-insensitive so the national ``CODE`` header is recognised
    from the ``code`` candidate (the file uses ``CODE``/``NAME``, not lowercase).
    """
    _print_header("5.", "MSOA code column detection")

    property_keys: list[str] = []
    for feature in features:
        for key in feature.get("properties", {}):
            if key not in property_keys:
                property_keys.append(key)
    by_lower = {key.lower(): key for key in property_keys}

    matched: str | None = None
    for candidate in CODE_COLUMN_CANDIDATES:
        if candidate in property_keys:
            matched = candidate
            break
        if candidate.lower() in by_lower:
            matched = by_lower[candidate.lower()]
            break

    if matched is None:
        print("   no MSOA code column found among candidates:")
        for candidate in CODE_COLUMN_CANDIDATES:
            print(f"     - {candidate}")
        print(f"   all property keys present: {property_keys}")
        print("   STOP: without a code column the codes cannot be compared.")
        return None

    print(f"   candidates tried: {list(CODE_COLUMN_CANDIDATES)}")
    print(f"   matched column:  {matched!r}")
    return matched


def report_code_coverage(features: list[dict[str, Any]], code_column: str) -> None:
    """6. Compare the file's codes with Bristol's canonical MSOA code list."""
    _print_header("6.", "Bristol MSOA coverage")

    bristol_codes = msoa_codes_by_name(load_ons_age(str(ONS_AGE_CSV)))
    print(f"   canonical Bristol codes (from {ONS_AGE_CSV.name}): {len(bristol_codes)}")
    if len(bristol_codes) != EXPECTED_BRISTOL_MSOAS:
        print(
            f"   WARNING: expected {EXPECTED_BRISTOL_MSOAS} Bristol MSOAs, "
            f"got {len(bristol_codes)}."
        )

    file_codes = {
        str(feature.get("properties", {}).get(code_column)).strip()
        for feature in features
        if feature.get("properties", {}).get(code_column) is not None
    }

    found = sorted(code for code in bristol_codes if code in file_codes)
    missing = sorted(code for code in bristol_codes if code not in file_codes)

    print(f"   found in file: {len(found)} / {len(bristol_codes)}")
    if missing:
        print(f"   MISSING ({len(missing)}): {missing}")
    else:
        print("   missing: none -- every Bristol MSOA is present")

    extra = len(file_codes - set(bristol_codes))
    print(f"   non-Bristol codes also in file: {extra}")


def report_bounds(frame: Any) -> None:
    """7. Print total_bounds and warn if it leaves the expected Bristol window."""
    _print_header("7.", "total_bounds vs expected Bristol extent")
    if frame is None:
        print("   skipped (geopandas unavailable).")
        return

    minx, miny, maxx, maxy = frame.total_bounds
    print(f"   total_bounds (minx, miny, maxx, maxy): "
          f"[{minx:.4f}, {miny:.4f}, {maxx:.4f}, {maxy:.4f}]")
    print(f"   expected lon {EXPECTED_LON}, lat {EXPECTED_LAT}")

    lon_ok = EXPECTED_LON[0] <= minx and maxx <= EXPECTED_LON[1]
    lat_ok = EXPECTED_LAT[0] <= miny and maxy <= EXPECTED_LAT[1]
    if lon_ok and lat_ok:
        print("   OK: bbox fits inside the expected Bristol extent.")
    else:
        print("   WARNING: bbox extends beyond the expected Bristol extent "
              "(file likely covers a wider area than just Bristol).")


def report_geometry_health(frame: Any) -> None:
    """8. Print counts of null, empty and invalid geometries."""
    _print_header("8.", "Geometry health (null / empty / invalid)")
    if frame is None:
        print("   skipped (geopandas unavailable).")
        return

    geometries = frame.geometry
    null_count = int(geometries.isna().sum())
    empty_count = int(geometries.is_empty.sum())
    not_null = geometries[geometries.notna()]
    invalid_count = int((~not_null.is_valid).sum())

    print(f"   null geometries:    {null_count}")
    print(f"   empty geometries:   {empty_count}")
    print(f"   invalid geometries: {invalid_count}")


def main() -> None:
    """Run every diagnostic step in order and print a summary."""
    print("=" * 72)
    print(f"check_boundaries.py -- diagnostics for {BOUNDARIES_PATH.name}")
    print("=" * 72)

    report_file_size()

    data = load_geojson()
    features = data.get("features", [])
    report_property_keys(features)

    frame = report_geopandas()

    code_column = detect_code_column(features)
    if code_column is None:
        print("\nStopping after step 5: no MSOA code column to compare.")
        return

    report_code_coverage(features, code_column)
    report_bounds(frame)
    report_geometry_health(frame)

    print("\n" + "=" * 72)
    print("Done.")
    print("=" * 72)


if __name__ == "__main__":
    main()

