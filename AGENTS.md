- **Language**: Always communicate with the user in English. All prompts, explanations, and code comments must be in English.

# Urban Climate Analytics for Bristol

## What this project is
A self-serve Streamlit software product for UK local councils (starting with Bristol City Council). It ranks city areas by climate action priority by integrating three open datasets. The product is NOT a consulting service and NOT a temperature dashboard — it is a decision-support tool that councils use independently.

## Data sources (all in data/)
- **LACS** (Met Office Local Authority Climate Service) — climate projections at ~1 km resolution, reported at **MSOA level** (e.g. `data/summer_days_uk.csv`: `CODE` = MSOA code such as `E02000001`, 8,678 unique codes, no duplicates). Files may be CSV, GeoJSON, or PDF.
- **ONS** (Office for National Statistics) — demographic vulnerability indicators at **MSOA level** for the MVP (`MSOA21CD`): % aged 65+, income deprivation (IMD), % bad/very bad health. Note: the ONS TS007 age file (`data/ons_age_msoa.csv`) and the general health file (`data/ons_health_msoa.csv`, the `General health: ...` columns) both name their MSOA identifier column `geography code` (not `MSOA21CD`), so `ons_loader.py` renames it to `msoa21cd` on load. LSOA-level indicators are a Phase 3 refinement (see Roadmap).
- **OS / Bristol Open Data** — ward/MSOA boundaries as GeoJSON.

## Join keys
- **Primary MVP join (direct, no lookup needed):** LACS `CODE` ↔ ONS `MSOA21CD` — both are MSOA-level codes (e.g. `E02000001`). The ONS TS007 age file (`data/ons_age_msoa.csv`) labels this column `geography code`; `ons_loader.py` renames it to `msoa21cd` on load, so the join is direct on the MSOA **value**. LACS codes are already MSOA, so the LACS↔ONS join requires no crosswalk table and no aggregation.
- **Loaded column names are lowercase:** LACS `code` (raw `CODE`) and ONS `msoa21cd` (logical name `MSOA21CD`; the raw header in the TS007 CSV is literally `geography code`); the join matches on the MSOA **value** (e.g. `E02000001`), not on the column name.
- Boundaries: `WARD_NAME` or `NAME` (depending on layer)
- If boundaries are at ward level while data is at MSOA level, use the ONS "MSOA (2021) to Electoral Ward (2026) Best Fit Lookup".
- **City scoping (Bristol):** Bristol is selected by an **explicit list of 57 MSOA codes** — every MSOA whose ONS `geography` / LACS `NAME` is `Bristol <n>` (the `E02003012`–`E02003068` block plus 8 `E020069xx` codes added in the 2021 review) — **not** by a single code prefix. The prefix `E020030` also matches 46 MSOAs of Bath and North East Somerset, North Somerset and South Gloucestershire (95 MSOAs in total) while missing those 8 Bristol MSOAs, so a prefix is only ever a fallback. `prioritisation.compute_priority(..., msoa_codes=...)` takes the explicit list (build it with `prioritisation.msoa_codes_by_name(ons_age_df)`); `city_code_prefix` is used only when no list is supplied.
- **Phase 3 only (LSOA refinement):** LSOA indicators are aggregated **up** to MSOA using the ONS "LSOA (2021) to MSOA (2021) Best Fit Lookup" — aggregation always goes LSOA → MSOA, never MSOA → LSOA.

## Planned modules
- `lacs_loader.py` — load and parse LACS data; auto-detects the measure prefix from the file's columns (e.g. "Summer Days" → `summer_days_*`, "Tropical Nights" → `tropical_nights_*`), so future LACS files (Winter Precipitation, Frost Days, etc.) load without arguments
- `ons_loader.py` — load ONS, build composite vulnerability index at MSOA level. `load_ons_age(filepath)` returns the 65+ indicator (`pct_65_plus`); `load_ons_health(filepath)` returns the health indicator `pct_bad_health = (bad_health + very_bad_health) / total_pop * 100` (the % of residents in bad or very bad health). Both rename the raw `geography code` column to `msoa21cd` and return all MSOAs without filtering. MVP: ONS is already at MSOA, so it joins directly to LACS on the MSOA code (no aggregation). Phase 3: aggregate LSOA → MSOA, then MSOA → ward if needed. City scoping: `compute_priority(lacs_df, ons_age_df, ons_health_df, msoa_codes=...)` scores exactly the supplied MSOA codes (Bristol's 57 via `msoa_codes_by_name`) and falls back to `city_code_prefix` only when no list is given
- `prioritisation.py` — compute priority = climate_risk × vulnerability, generate justification text
- `app.py` — Streamlit UI (map + ranked list + justification template)

## Code style
- Python 3.10+
- Type hints on all public functions
- Docstrings (Google style)
- pandas / geopandas for data; Streamlit + Folium/PyDeck for UI

## Roadmap (NOT to be implemented in Phase 1)
Phase 3 (months 7–9): Dagster/Prefect, PostgreSQL+PostGIS, FastAPI, scikit-learn, Docker. Also in Phase 3: LSOA-level ONS data as a refinement, aggregated **up** to MSOA via the ONS LSOA (2021) → MSOA (2021) Best Fit Lookup (never disaggregated MSOA → LSOA). This is documented as future work only.

## Phase 2 Engineering Requirements
For Phase 2, when adding new features (e.g., Grant Module), the codebase must be upgraded:
- **Refactor:** Move all `.py` logic files into a `src/` folder (create `src/__init__.py`). Keep `app.py` in the root as a thin entrypoint that imports from `src`.
- **Tests:** Move all `test_*.py` files into a `tests/` folder. 
- **CI:** Create `.github/workflows/ci.yml` to run `pytest` on every push to `main`.
- **Error Handling:** Wrap file reads in `app.py` with `st.error()` so the app shows a user-friendly message if `app_data/` is missing, instead of crashing with a traceback.

## Rules for the agent
- Do not commit raw data files in `data/` to git (they are in .gitignore).
  Runtime inputs for the deployed app live in `app_data/` (small, derived CSVs +
  reprojected GeoJSON); `app_data/` IS committed. Raw downloads stay in `data/`.
- Do not add dependencies beyond pandas, geopandas, streamlit, folium/pydeck, pdfplumber without asking.
- When a task involves a methodological decision (how to weight indices, how to join layers), ask the user first — do not guess.

## Shell environment

- Terminal in VS Code is **cmd.exe (Command Prompt)**, NOT Git Bash and NOT PowerShell.
- Use **cmd-compatible** commands only:
  - `dir` for listing and `type` for reading files (instead of `ls`, `cat`)
  - `where X` instead of `command -v X`
  - `2>nul` instead of `2>/dev/null`
  - `&` (or `&&`) to chain commands
- Do **NOT** use bash syntax: `command -v`, `2>/dev/null`, `ls`, `cat`,
  `grep`, `sed`, `awk`, `find`.
- Python and conda work normally: `python ...`, `conda ...`.

## Cline vs Terminal (important)
- **Long-running commands** (package installs, data downloads, reprojection): run **ONLY manually in the terminal**. Cline in agent mode does not wait for completion and interrupts the process, or gets stuck looping on log reading.
- **Fast commands** (version check, `conda env list`, `dir`): can be given to Cline, but manual is preferred to see the output.
- **Creating/editing files**: use Cline only (it verifies syntax).
- **File checks (read-only)**: use Cline.
- **Rule**: if a command takes longer than 5 seconds, Cline should not run it; instead, ask the user to run it in the terminal.

## CRS and pyproj (important)
- Input boundaries (msoa_boundaries.geojson) are in EPSG:27700 (metres).
- Output boundaries (msoa_boundaries_4326.geojson) are in EPSG:4326 (degrees).
- **NEVER call to_crs at runtime in app.py.** Always use the ready-made `_4326.geojson`.
- If a pyproj script hangs on `Transforming coordinates...` — **enable VPN**. pyproj tries to download grid shift files (OSTN15) from overseas servers; without VPN it hangs.
- If there is no VPN — use `allow_ballpark=True` in `Transformer.from_crs()` (accuracy 2-5 metres, which is enough for a district map).
- Do not overwrite the original `data/msoa_boundaries.geojson`.

