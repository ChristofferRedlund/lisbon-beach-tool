"""
Step 5: Dissolve Voronoi polygons by drive-time tier.
Produces a small GeoJSON (one polygon per tier) used as the overview layer.
Output: data/postcode_voronoi_tiers.geojson
"""

import json
from pathlib import Path
from shapely.geometry import shape, mapping
from shapely.ops import unary_union

DATA_DIR = Path(__file__).parent.parent / "data"
IN_PATH  = DATA_DIR / "postcode_voronoi.geojson"
OUT_PATH = DATA_DIR / "postcode_voronoi_tiers.geojson"

TIERS = [
    (None, 10,  "#00441b", "< 10 min"),
    (10,   20,  "#1a9641", "10-20 min"),
    (20,   30,  "#a6d96a", "20-30 min"),
    (30,   40,  "#ffffbf", "30-40 min"),
    (40,   60,  "#fdae61", "40-60 min"),
    (60,   None,"#d7191c", "> 60 min"),
]


def tier_for(mins):
    if mins is None:
        return None
    for lo, hi, color, label in TIERS:
        if (lo is None or mins >= lo) and (hi is None or mins < hi):
            return label
    return None


def main():
    fc = json.loads(IN_PATH.read_text(encoding="utf-8"))
    print(f"Loaded {len(fc['features'])} postcode polygons")

    buckets = {label: [] for _, _, _, label in TIERS}

    for feat in fc["features"]:
        mins  = feat["properties"].get("drive_time_mins")
        label = tier_for(mins)
        if label:
            geom = shape(feat["geometry"])
            if geom.is_valid:
                buckets[label].append(geom)

    features = []
    for lo, hi, color, label in TIERS:
        polys = buckets[label]
        if not polys:
            continue
        dissolved = unary_union(polys)
        features.append({
            "type": "Feature",
            "geometry": mapping(dissolved),
            "properties": {
                "tier":  label,
                "color": color,
                "lo":    lo,
                "hi":    hi,
            },
        })
        print(f"  {label}: {len(polys)} polygons dissolved")

    out = {"type": "FeatureCollection", "features": features}
    OUT_PATH.write_text(json.dumps(out), encoding="utf-8")
    size_kb = OUT_PATH.stat().st_size // 1024
    print(f"Wrote {len(features)} tier polygons -> {OUT_PATH} ({size_kb} KB)")


if __name__ == "__main__":
    main()
