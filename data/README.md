# Raw Data — How to Obtain and Prepare

This `data/` folder holds the **raw source downloads**. They are **git-ignored**
(see `.gitignore`) and are only needed for **local development** — the deployed app
reads the pre-processed, committed files in `app_data/` (see the repository
`README.md` and `AGENTS.md`).

## Files the project expects

| File | Dataset |
|------|---------|
| `data/summer_days_uk.csv` | Met Office LACS — Summer Days (2 °C) |
| `data/tropical_nights_uk.csv` | Met Office LACS — Tropical Nights (2 °C) |
| `data/ons_age_msoa.csv` | ONS TS007 (Age), MSOA |
| `data/ons_health_msoa.csv` | ONS TS037 (General Health), MSOA |
| `data/msoa_boundaries.geojson` | ONS MSOA 2021 boundaries (EPSG:27700) |
| `data/msoa_boundaries_4326.geojson` | Reprojected boundaries (EPSG:4326) — generated in step 4 |

## 1. LACS (Met Office) — climate projections
1. Open the Met Office Climate Data Portal: https://climatedataportal.metoffice.gov.uk/
2. Download the **Summer Days** and **Tropical Nights** measures for the **2 °C**
   warming scenario, at MSOA level.
3. Save them as `data/summer_days_uk.csv` and `data/tropical_nights_uk.csv`.

`lacs_loader.load_lacs` detects the measure prefix from the column headers, so no
column renaming is needed.

## 2. ONS (Nomis) — demographic vulnerability
1. Open Nomis: https://www.nomisweb.co.uk/
2. Download these tables for **MSOA** geography:
   - **TS007** (Age) — save as `data/ons_age_msoa.csv`
   - **TS037** (General Health) — save as `data/ons_health_msoa.csv`

Both files label the MSOA identifier column `geography code`; `ons_loader.py`
renames it to `msoa21cd` on load, so the join to LACS is on the MSOA code value.

## 3. Boundaries (ONS Geography) — MSOA polygons
1. Open the ONS Open Geography Portal: https://geoportal.statistics.gov.uk/
2. Download the **MSOA 2021** boundaries as **GeoJSON** in **EPSG:27700**
   (British National Grid).
3. Save as `data/msoa_boundaries.geojson`. Keep this original file unchanged.

## 4. Reprojection — generate the EPSG:4326 boundaries
The app reads `data/msoa_boundaries_4326.geojson` (EPSG:4326, degrees), so derive it
from the 27700 file by running, from the project root:
```
python reproject_boundaries.py
```
This reads `data/msoa_boundaries.geojson` (EPSG:27700) and writes
`data/msoa_boundaries_4326.geojson` (EPSG:4326). If your checkout also has a
`fast_reproject.py`, you may run that instead; `reproject_boundaries.py` is the
tracked script.

> If the script hangs on `Transforming coordinates...`, pyproj is trying to fetch
> OSTN15 grid-shift files. Enable a VPN, or use `allow_ballpark=True` in
> `Transformer.from_crs()` (2–5 m accuracy — fine for this map).

## Note
The **deployed app** uses the pre-processed files in **`app_data/`**, so the raw
downloads above are only needed for **local development** (running the app or the
tests, and regenerating `app_data/`). `app_data/` is committed; everything in
`data/` is git-ignored — see `AGENTS.md`.
