"""
Step 3: ORS matrix API — driving time from each postcode centroid to each beach.
For each postcode: store nearest beach name + drive time in minutes.
Output: data/postcode_beach_times.csv

Candidate pre-filter: for each postcode only route to its K=5 nearest beaches by
crow-flies distance. Within each batch the per-postcode candidate sets are unioned
so one ORS call covers the whole batch.

BATCH_SIZE is 150 (same as before). With K=5 and geographic clustering the union per
batch is typically 10–20 beaches (~1800 pairs), well under ORS's 3500-pair limit.
A runtime guard halves the batch if the union × batch size would exceed MAX_PAIRS.
"""

import time
import math
import requests
import pandas as pd
from pathlib import Path

API_KEY = "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6IjBiMmRhN2NkZDZlYzQ3Y2VhYWI1ODYyYzM2YmU2ZDBmIiwiaCI6Im11cm11cjY0In0="
MATRIX_URL = "https://api.openrouteservice.org/v2/matrix/driving-car"

DATA_DIR = Path(__file__).parent.parent / "data"
CENTROIDS_PATH = DATA_DIR / "postcode_centroids.csv"
BEACHES_PATH   = DATA_DIR / "beaches.csv"
OUT_PATH       = DATA_DIR / "postcode_beach_times.csv"

# ORS free tier: 3500 pairs per request, 40 req/min
K_CANDIDATES  = 5     # crow-flies nearest beaches to consider per postcode
BATCH_SIZE    = 150   # postcodes per request; guard below splits if union × batch > 3500
MAX_PAIRS     = 3400  # safety margin under ORS 3500-pair limit
REQUEST_DELAY = 2.0   # seconds between requests


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Crow-flies distance in km between two lat/lng points."""
    R = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def nearest_beach_indices(lat: float, lng: float,
                          beach_lats: list, beach_lngs: list,
                          k: int = K_CANDIDATES) -> list[int]:
    """Return indices of the K crow-flies nearest beaches."""
    dists = [haversine_km(lat, lng, blat, blng)
             for blat, blng in zip(beach_lats, beach_lngs)]
    return sorted(range(len(dists)), key=lambda i: dists[i])[:k]


def ors_matrix(sources: list[list], destinations: list[list]) -> list[list]:
    """
    Call ORS matrix API.
    sources / destinations: list of [lng, lat] pairs.
    Returns duration matrix (seconds) as list-of-lists, sources × destinations.
    """
    all_locations = sources + destinations
    src_indices  = list(range(len(sources)))
    dst_indices  = list(range(len(sources), len(sources) + len(destinations)))

    payload = {
        "locations": all_locations,
        "sources":      src_indices,
        "destinations": dst_indices,
        "metrics":      ["duration"],
        "units":        "m",
    }
    headers = {
        "Authorization": API_KEY,
        "Content-Type":  "application/json",
    }
    resp = requests.post(MATRIX_URL, json=payload, headers=headers, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"ORS error {resp.status_code}: {resp.text[:300]}")
    return resp.json()["durations"]


def load_checkpoint(path: Path) -> set:
    """Return set of already-processed postcodes from a partial output file."""
    if not path.exists():
        return set()
    df = pd.read_csv(path)
    return set(df["postcode"].astype(str).tolist())


def append_results(rows: list[dict], path: Path, write_header: bool) -> None:
    pd.DataFrame(rows).to_csv(path, mode="a", header=write_header, index=False)


def main():
    centroids = pd.read_csv(CENTROIDS_PATH)
    beaches   = pd.read_csv(BEACHES_PATH)

    # Resume: skip postcodes already written to the output file
    done = load_checkpoint(OUT_PATH)
    if done:
        print(f"Resuming: {len(done)} postcodes already done, skipping...")
        centroids = centroids[~centroids["postcode"].astype(str).isin(done)].reset_index(drop=True)
    write_header = len(done) == 0  # only write CSV header on a fresh run

    print(f"Centroids to process: {len(centroids)}   Beaches: {len(beaches)}")

    beach_lats  = beaches["lat"].tolist()
    beach_lngs  = beaches["lng"].tolist()
    beach_names = beaches["name"].tolist()

    # Precompute K crow-flies candidates for every postcode
    print(f"Pre-computing K={K_CANDIDATES} crow-flies candidates per postcode...", flush=True)
    all_candidates = [
        nearest_beach_indices(row.lat, row.lng, beach_lats, beach_lngs)
        for _, row in centroids.iterrows()
    ]

    total_batches = (len(centroids) + BATCH_SIZE - 1) // BATCH_SIZE
    naive_pairs   = len(centroids) * len(beaches)
    filtered_pairs = len(centroids) * K_CANDIDATES

    print(f"\n{len(centroids)} centroids × {len(beaches)} beaches")
    print(f"Naive pairs: {naive_pairs:,}  →  approx pairs with K={K_CANDIDATES}: ~{filtered_pairs:,}")
    print(f"{total_batches} batches of up to {BATCH_SIZE} centroids, "
          f"~{int(total_batches * REQUEST_DELAY)}s minimum between-batch delay\n")

    run_start = time.time()

    for batch_idx in range(total_batches):
        start_i = batch_idx * BATCH_SIZE
        end_i   = min(start_i + BATCH_SIZE, len(centroids))
        batch   = centroids.iloc[start_i:end_i]
        batch_candidates = all_candidates[start_i:end_i]

        # Union of all candidate beach indices for this batch
        union_indices = sorted(set(idx for cands in batch_candidates for idx in cands))
        pairs = len(batch) * len(union_indices)
        if pairs > MAX_PAIRS:
            raise RuntimeError(
                f"Batch {batch_idx + 1}: {len(batch)} postcodes × {len(union_indices)} beaches "
                f"= {pairs} pairs exceeds ORS limit {MAX_PAIRS}. Reduce BATCH_SIZE."
            )

        beach_locs_batch = [[beach_lngs[i], beach_lats[i]] for i in union_indices]
        centroid_locs    = [[row.lng, row.lat] for _, row in batch.iterrows()]

        elapsed = time.time() - run_start
        if batch_idx > 0:
            avg_per_batch = elapsed / batch_idx
            remaining = avg_per_batch * (total_batches - batch_idx)
            eta_str = f"  ETA ~{int(remaining)}s remaining"
        else:
            eta_str = ""

        print(f"[{batch_idx + 1}/{total_batches}] "
              f"postcodes {batch.iloc[0]['postcode']}–{batch.iloc[-1]['postcode']} "
              f"({len(batch)} postcodes × {len(union_indices)} beaches = {pairs} pairs)"
              f"{eta_str} ...", end=" ", flush=True)

        t0 = time.time()
        durations = ors_matrix(centroid_locs, beach_locs_batch)
        api_ms = int((time.time() - t0) * 1000)

        batch_rows = []
        for i, (_, centroid) in enumerate(batch.iterrows()):
            row_durations = durations[i]
            valid = [(d, union_indices[j]) for j, d in enumerate(row_durations) if d is not None]
            if not valid:
                nearest_beach = None
                drive_time    = None
            else:
                min_dur, min_j = min(valid)
                nearest_beach = beach_names[min_j]
                drive_time    = round(min_dur / 60, 1)

            batch_rows.append({
                "postcode":        centroid["postcode"],
                "lat":             centroid["lat"],
                "lng":             centroid["lng"],
                "nearest_beach":   nearest_beach,
                "drive_time_mins": drive_time,
                "concelho":        centroid["concelho"],
            })

        append_results(batch_rows, OUT_PATH, write_header)
        write_header = False

        print(f"done ({api_ms}ms)")

        if batch_idx < total_batches - 1:
            print(f"    sleeping {REQUEST_DELAY}s ...", end="\r", flush=True)
            time.sleep(REQUEST_DELAY)

    total_elapsed = int(time.time() - run_start)
    print(f"\nCompleted in {total_elapsed}s")

    out = pd.read_csv(OUT_PATH)
    unreachable = out["nearest_beach"].isna().sum()
    if unreachable:
        print(f"\nWarning: {unreachable} postcodes had no reachable beach (check coordinates)")

    print(f"\nTotal rows in output: {len(out)}")
    print(f"Drive time range: {out['drive_time_mins'].min()}–{out['drive_time_mins'].max()} min")
    print(f"\nBeach popularity (nearest for most postcodes):")
    print(out["nearest_beach"].value_counts().to_string())


if __name__ == "__main__":
    main()
