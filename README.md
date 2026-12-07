# Urban Climate Analytics for Bristol

A self-serve decision-support tool for UK local councils. It ranks Bristol's 57 MSOAs by climate action priority, combining climate risk projections with demographic vulnerability.

## The Problem
Councils have access to climate data (Met Office LACS) and demographic data (ONS Census), but they lack a tool to combine them into an actionable priority list. This leads to inefficient allocation of resources.

## The Solution
A Streamlit-based software product that:
1. Integrates three datasets: Met Office LACS (climate), ONS Census (vulnerability), and ONS Geography (boundaries).
2. Calculates a priority score: `Priority = Climate Risk × Vulnerability`.
3. Visualises results on an interactive map and a ranked list.

## Tech Stack
Python 3.11, Streamlit, GeoPandas, PyProj, Folium, Pandas, Conda.

## Live Demo
👉 [Try the app here](https://bristol-climate-priority.streamlit.app)

![App Screenshot](screenshot.png)

## How to Run
1. Clone the repo.
2. Create environment: `conda create -n geo_env python=3.11`, `conda activate geo_env`, `conda install -c conda-forge geopandas streamlit folium pandas pyproj -y`.
3. Download raw data (LACS, ONS) into the `data/` folder.
4. Run: `streamlit run app.py`.

## Methodology
- `Climate Risk` = 0.5 * normalised(Summer Days) + 0.5 * normalised(Tropical Nights)
- `Vulnerability` = 0.5 * normalised(% aged 65+) + 0.5 * normalised(% bad health)
- `Priority` = Climate Risk × Vulnerability

All indicators are min-max normalised across Bristol's 57 MSOAs.

## Status
Phase 1 MVP complete: working map, ranked list, justification tab. Next: Grant module (Tree Fund / LNRS matching).

## Validation
The model's top-ranked area is **Bristol 056 (Barton Hill / Lawrence Hill)**. This aligns with Bristol City Council's own assessments identifying this area as highly vulnerable to heat and socio-economic deprivation. The priority score combines Met Office LACS climate projections (2°C warming scenario) with ONS Census 2021 vulnerability indicators.

## Roadmap
- **Phase 1 (Done)**: MVP — MSOA-level climate priority ranking, interactive map, justification tab.
- **Phase 2 (In Progress)**: Grant module (£79M Tree Fund / LNRS matching), automated data refresh (cron), modular loaders. *Engineering upgrades:* refactor code into `src/` package, add GitHub Actions CI (pytest), add error handling in Streamlit UI.
- **Phase 3 (Planned)**: Orchestration (Dagster/Prefect), PostGIS storage, FastAPI `/api/v1/priority`, ML risk forecasting, Docker.

## Data Sources
Met Office LACS, ONS Census 2021, OpenStreetMap.
