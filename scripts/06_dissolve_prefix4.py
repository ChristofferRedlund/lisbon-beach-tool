"""
Step 6: Dissolve Voronoi polygons by 4-digit postcode prefix.
Produces ~127 polygons used as the intermediate drill-down layer.
Output: data/postcode_voronoi_prefix4.geojson
"""

import json
from pathlib import Path
from shapely.geometry import shape, mapping
from shapely.ops import unary_union

DATA_DIR = Path(__file__).parent.parent / "data"
IN_PATH  = DATA_DIR / "postcode_voronoi.geojson"
OUT_PATH = DATA_DIR / "postcode_voronoi_prefix4.geojson"


def main():
    fc = json.loads(IN_PATH.read_text(encoding="utf-8"))
    print(f"Loaded {len(fc['features'])} postcode polygons")

    buckets = {}
    for feat in fc["features"]:
        pc = feat["properties"].get("postcode", "")
        p4 = pc[:4]
        if not p4:
            continue
        geom = shape(feat["geometry"])
        if geom.is_valid:
            buckets.setdefault(p4, []).append(geom)

    features = []
    for prefix in sorted(buckets):
        dissolved = unary_union(buckets[prefix])
        features.append({
            "type": "Feature",
            "geometry": mapping(dissolved),
            "properties": {"prefix": prefix},
        })

    out = {"type": "FeatureCollection", "features": features}
    OUT_PATH.write_text(json.dumps(out), encoding="utf-8")
    size_kb = OUT_PATH.stat().st_size // 1024
    print(f"Wrote {len(features)} prefix polygons -> {OUT_PATH} ({size_kb} KB)")


if __name__ == "__main__":
    main()
