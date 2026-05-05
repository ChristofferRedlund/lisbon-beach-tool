"""
Lookup beach coordinates via Nominatim (OpenStreetMap).
Queries all beaches in beaches.csv, prints a comparison table, and writes
data/beaches_proposed.csv for review — does NOT modify beaches.csv.

For beaches where no result is within MAX_SHIFT_M, prints the top Nominatim
candidates so you can identify the correct OSM name to use.

Usage: python scripts/lookup_beach_coords.py
"""

import time
import requests
import pandas as pd
from pathlib import Path

DATA_DIR   = Path(__file__).parent.parent / "data"
IN_PATH    = DATA_DIR / "beaches.csv"
OUT_PATH   = DATA_DIR / "beaches_proposed.csv"

NOMINATIM  = "https://nominatim.openstreetmap.org/search"
HEADERS    = {"User-Agent": "lisbon-beach-travel-tool/1.0 (christoffer.redlund@gmail.com)"}
RATE_LIMIT = 1.1  # seconds between requests (Nominatim policy: max 1/s)

# Greater Lisbon bounding box — viewbox format: left,top,right,bottom (lng,lat)
VIEWBOX = "-9.65,39.45,-8.45,37.75"

# Results further than this from current coords are treated as wrong matches.
MAX_SHIFT_M = 3_000


def _dist_m(lat1, lng1, lat2, lng2) -> float:
    return (((lat2 - lat1) * 111_000) ** 2 + ((lng2 - lng1) * 88_000) ** 2) ** 0.5


def _fetch(q: str, bounded: int) -> list:
    time.sleep(RATE_LIMIT)
    params = {
        "q":            q,
        "format":       "json",
        "limit":        5,
        "addressdetails": 0,
        "countrycodes": "pt",
        "viewbox":      VIEWBOX,
        "bounded":      bounded,
    }
    r = requests.get(NOMINATIM, headers=HEADERS, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def query(name: str, cur_lat: float, cur_lng: float) -> tuple:
    """
    Returns (lat, lng, display_name, dist_m) for the best hit, or None.
    Tries bounded search first, falls back to unbounded for edge beaches.
    """
    results = _fetch(name, bounded=1) or _fetch(name, bounded=0)

    if not results:
        return None

    best, best_dist, best_name = None, float("inf"), ""
    for hit in results:
        lat, lng = float(hit["lat"]), float(hit["lon"])
        d = _dist_m(cur_lat, cur_lng, lat, lng)
        if d < best_dist:
            best = (lat, lng)
            best_dist = d
            best_name = hit.get("display_name", "")

    if best_dist <= MAX_SHIFT_M:
        return best[0], best[1], best_name, best_dist
    else:
        # Return all candidates so the caller can print them
        candidates = [
            (float(h["lat"]), float(h["lon"]), h.get("display_name", ""),
             _dist_m(cur_lat, cur_lng, float(h["lat"]), float(h["lon"])))
            for h in results
        ]
        return None, None, None, candidates


def main():
    beaches = pd.read_csv(IN_PATH)
    rows = []
    no_match = []

    print(f"Querying Nominatim for {len(beaches)} beaches ...\n")
    print(f"{'Beach':<35} {'Cur lat':>8} {'Cur lng':>9}  {'New lat':>8} {'New lng':>9}  {'Shift':>8}  Matched OSM name")
    print("-" * 130)

    for _, row in beaches.iterrows():
        name    = row["name"]
        cur_lat = row["lat"]
        cur_lng = row["lng"]

        result = query(name, cur_lat, cur_lng)
        new_lat, new_lng = cur_lat, cur_lng
        osm_name = ""

        if result[0] is not None:
            new_lat, new_lng, osm_name, dist_m = result
            shift = f"~{dist_m:.0f} m" if dist_m > 50 else "< 50 m"
            # Truncate display_name to first two comma-separated parts for readability
            osm_short = ", ".join(osm_name.split(", ")[:2])
            print(f"{name:<35} {cur_lat:>8.4f} {cur_lng:>9.4f}  {new_lat:>8.4f} {new_lng:>9.4f}  {shift:>8}  {osm_short}")
        else:
            candidates = result[3]
            print(f"{name:<35} {cur_lat:>8.4f} {cur_lng:>9.4f}  {'—':>8} {'—':>9}  {'NO MATCH':>8}  (keeping current)")
            no_match.append((name, cur_lat, cur_lng, candidates))

        rows.append({
            "name":             name,
            "lat":              new_lat,
            "lng":              new_lng,
            "zone":             row["zone"],
            "notes":            row["notes"],
            "nominatim_found":  result[0] is not None,
        })

    if no_match:
        print(f"\n{'─'*130}")
        print("NO MATCH details — top Nominatim candidates (use these to find the right OSM name):\n")
        for name, cur_lat, cur_lng, candidates in no_match:
            print(f"  {name} (current: {cur_lat}, {cur_lng})")
            for lat, lng, dname, dist in sorted(candidates, key=lambda x: x[3])[:3]:
                short = ", ".join(dname.split(", ")[:3])
                print(f"    {dist:>7.0f} m  {lat:.4f}, {lng:.4f}  →  {short}")
            print()

    proposed = pd.DataFrame(rows)
    proposed.to_csv(OUT_PATH, index=False)
    print(f"Proposed coords written to {OUT_PATH}")
    print("Review above, then run:  python scripts/apply_beach_coords.py")


if __name__ == "__main__":
    main()
