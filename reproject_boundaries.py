import geopandas as gpd

SRC = "data/msoa_boundaries.geojson"
DST = "data/msoa_boundaries_4326.geojson"

print("Reading file...")
g = gpd.read_file(SRC)
print("before bbox:", g.total_bounds)
print("declared crs:", g.crs)

print("Reprojecting to EPSG:4326...")
g = g.set_crs(27700, allow_override=True).to_crs(4326)
print("after bbox:", g.total_bounds)

print("Saving...")
g.to_file(DST, driver="GeoJSON")
print(f"Done! Saved to {DST}, features: {len(g)}")
