"""
Step 4: Generate Voronoi polygons from postcode centroids, clipped to
a land polygon built from OSM natural=coastline ways (same data CartoDB uses).
Output: data/postcode_voronoi.geojson
Requires: scipy, shapely  (pip install scipy shapely)
"""

import json
import math
import numpy as np
import pandas as pd
import requests
from pathlib import Path
from scipy.spatial import Voronoi
from shapely.geometry import Polygon, LineString, Point, shape, mapping, box as shapely_box
from shapely.ops import unary_union, polygonize

DATA_DIR = Path(__file__).parent.parent / "data"
IN_PATH  = DATA_DIR / "postcode_beach_times.csv"
OUT_PATH = DATA_DIR / "postcode_voronoi.geojson"

# Bounding box: (min_lng, min_lat, max_lng, max_lat)
BBOX = (-9.65, 37.75, -8.45, 39.45)

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]
COASTLINE_CACHE = DATA_DIR / "osm_coastline_ways.json"

HEADERS = {"User-Agent": "lisbon-beach-travel-tool/1.0 (christoffer.redlund@gmail.com)"}


def fetch_coastline(bbox):
    """Download OSM natural=coastline ways for the bbox via Overpass (cached)."""
    if COASTLINE_CACHE.exists():
        print(f"Using cached coastline: {COASTLINE_CACHE.name}")
        return
    min_lng, min_lat, max_lng, max_lat = bbox
    query = (
        f"[out:json][timeout:60];"
        f"(way[natural=coastline]({min_lat},{min_lng},{max_lat},{max_lng}););"
        f"out geom;"
    )
    print("Downloading OSM coastline via Overpass ...", end=" ", flush=True)
    last_err = None
    for url in OVERPASS_MIRRORS:
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=120)
            r.raise_for_status()
            COASTLINE_CACHE.write_bytes(r.content)
            print(f"done ({url.split('/')[2]})")
            return
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"All Overpass mirrors failed. Last error: {last_err}")


def load_land_mask(bbox) -> Polygon:
    """Build a land polygon from OSM coastline ways + bbox boundary.
    Identifies the land polygon as the one containing Lisbon."""
    fetch_coastline(bbox)

    min_lng, min_lat, max_lng, max_lat = bbox
    clip_box = shapely_box(min_lng, min_lat, max_lng, max_lat)

    data = json.loads(COASTLINE_CACHE.read_text(encoding="utf-8"))

    lines = []
    for el in data.get("elements", []):
        geom = el.get("geometry", [])
        if len(geom) >= 2:
            coords = [(n["lon"], n["lat"]) for n in geom]
            line = LineString(coords)
            clipped = line.intersection(clip_box)
            if not clipped.is_empty:
                lines.append(clipped)

    if not lines:
        raise ValueError("No coastline ways found — check bbox or Overpass availability")

    # Close polygons at the bbox edges
    lines.append(clip_box.boundary)

    polys = list(polygonize(unary_union(lines)))
    if not polys:
        raise ValueError("polygonize produced no polygons from coastline data")

    print(f"  Polygonized {len(lines)} line segments -> {len(polys)} polygon(s)")

    # Land is the polygon that contains Lisbon
    lisbon = Point(-9.139, 38.716)
    land_polys = [p for p in polys if p.contains(lisbon)]

    if not land_polys:
        raise ValueError("Could not identify land polygon (no polygon contains Lisbon)")

    land = unary_union(land_polys)
    print(f"  Land mask area: {land.area:.4f} sq-deg")
    return land


# Mirror-point padding — extend well beyond bbox so edge cells are bounded
PAD = 5.0


def voronoi_polygons(points: np.ndarray, bbox, clip_region: Polygon) -> list:
    """Return one Shapely Polygon per input point, clipped to clip_region (land only)."""
    min_lng, min_lat, max_lng, max_lat = bbox

    cx = (min_lng + max_lng) / 2
    cy = (min_lat + max_lat) / 2
    mirrors = np.array([
        [cx - PAD, cy], [cx + PAD, cy],
        [cx, cy - PAD], [cx, cy + PAD],
    ])
    all_points = np.vstack([points, mirrors])

    vor = Voronoi(all_points)

    result = []
    for i in range(len(points)):
        region_idx = vor.point_region[i]
        region = vor.regions[region_idx]
        if -1 in region or len(region) == 0:
            result.append(None)
            continue
        vertices = vor.vertices[region]
        poly = Polygon(vertices).intersection(clip_region)
        result.append(poly if not poly.is_empty else None)

    return result


def main():
    df = pd.read_csv(IN_PATH)
    print(f"Loaded {len(df)} postcodes")

    land_mask = load_land_mask(BBOX)
    points = df[["lng", "lat"]].values
    polys  = voronoi_polygons(points, BBOX, land_mask)

    features = []
    skipped = 0
    for i, (_, row) in enumerate(df.iterrows()):
        poly = polys[i]
        if poly is None:
            skipped += 1
            continue
        features.append({
            "type": "Feature",
            "geometry": mapping(poly),
            "properties": {
                "postcode":        row["postcode"],
                "nearest_beach":   None if isinstance(row["nearest_beach"], float) and math.isnan(row["nearest_beach"]) else row["nearest_beach"],
                "drive_time_mins": None if isinstance(row["drive_time_mins"], float) and math.isnan(row["drive_time_mins"]) else row["drive_time_mins"],
                "concelho":        row["concelho"],
                "lat":             row["lat"],
                "lng":             row["lng"],
            },
        })

    geojson = {"type": "FeatureCollection", "features": features}
    OUT_PATH.write_text(json.dumps(geojson), encoding="utf-8")
    print(f"Wrote {len(features)} polygons -> {OUT_PATH}")
    if skipped:
        print(f"  ({skipped} prefixes skipped — unbounded region)")


if __name__ == "__main__":
    main()
