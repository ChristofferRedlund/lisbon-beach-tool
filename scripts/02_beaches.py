"""
Fetch beaches from OSM and write data/beaches.csv.
Keeps named beaches that are mapped as a way OR have a wikidata tag.

Usage: python scripts/02_beaches.py
"""

import time
import requests
import pandas as pd
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"
OUT_PATH = DATA_DIR / "beaches.csv"

OVERPASS_MIRRORS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
HEADERS = {
    "User-Agent": "lisbon-beach-travel-tool/1.0 (christoffer.redlund@gmail.com)",
    "Accept": "*/*",
    "Content-Type": "application/x-www-form-urlencoded",
}

# Greater Lisbon / AML bounding box: south, west, north, east (Overpass order)
BBOX = (37.75, -9.65, 39.45, -8.45)

QUERY = """
[out:json][timeout:60];
(
  node["natural"="beach"]({s},{w},{n},{e});
  way["natural"="beach"]({s},{w},{n},{e});
  relation["natural"="beach"]({s},{w},{n},{e});
);
out center tags;
""".format(s=BBOX[0], w=BBOX[1], n=BBOX[2], e=BBOX[3])


def fetch_beaches() -> list[dict]:
    print("Querying Overpass API for natural=beach in Greater Lisbon ...")
    last_err = None
    for mirror in OVERPASS_MIRRORS:
        print(f"  Trying {mirror} ...")
        try:
            r = requests.post(mirror, data={"data": QUERY}, headers=HEADERS, timeout=90)
            if not r.ok:
                print(f"  HTTP {r.status_code} — response: {r.text[:300]}")
                r.raise_for_status()
            elements = r.json()["elements"]
            print(f"  Raw OSM elements returned: {len(elements)}")
            return elements
        except Exception as e:
            print(f"  Failed: {e}")
            last_err = e
            time.sleep(2)
    raise RuntimeError(f"All Overpass mirrors failed. Last error: {last_err}")


def extract(elements: list[dict]) -> pd.DataFrame:
    rows = []
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name") or tags.get("name:pt") or tags.get("alt_name") or ""

        if el["type"] == "node":
            lat, lng = el["lat"], el["lon"]
        elif "center" in el:
            lat, lng = el["center"]["lat"], el["center"]["lon"]
        else:
            continue

        wikidata = tags.get("wikidata", "")

        if not name:
            continue
        if not wikidata and el["type"] != "way":
            continue

        rows.append({
            "name":     name,
            "lat":      round(lat, 6),
            "lng":      round(lng, 6),
            "osm_type": el["type"],
            "osm_id":   el["id"],
            "wikidata": wikidata,
            "zone":     "",
            "notes":    tags.get("description", "") or tags.get("note", ""),
        })

    df = pd.DataFrame(rows)
    df = df.sort_values(["name", "lat"]).reset_index(drop=True)
    return df


def main():
    elements = fetch_beaches()
    df = extract(elements)

    ways  = df[df["osm_type"] == "way"]
    wikid = df[df["wikidata"] != ""]
    print(f"  Kept {len(df)} named beaches (way OR wikidata):")
    print(f"    {len(ways)} ways,  {len(wikid)} with wikidata tag\n")

    df.to_csv(OUT_PATH, index=False)
    print(f"Written to {OUT_PATH}")
    print()
    print("Beaches:")
    for _, row in df.iterrows():
        print(f"  {row['name']:<45}  {row['lat']:.4f}, {row['lng']:.4f}  [{row['osm_type']}]  {row['wikidata']}")

    print(f"""
Next steps:
  python scripts/03_routing.py          # ~40 min
  python scripts/04_voronoi_geojson.py
  python scripts/05_dissolve_tiers.py
  python scripts/build_frontend.py
""")


if __name__ == "__main__":
    main()
