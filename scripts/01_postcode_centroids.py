"""
Step 1: Download postcode CSVs from centraldedados/enderecos,
keep individual 7-digit postcodes (NNNN-NNN) with their lat/lng centroids.
Output: data/postcode_centroids.csv
"""

import requests
import pandas as pd
from io import StringIO
from pathlib import Path

CONCELHOS = [
    # North bank
    "lisboa", "sintra", "cascais", "oeiras", "amadora",
    "odivelas", "loures", "mafra", "vila-franca-de-xira",
    # South bank
    "almada", "seixal", "barreiro", "moita", "montijo",
    "alcochete", "setubal", "sesimbra", "palmela",
]

RAW_URL = "https://raw.githubusercontent.com/centraldedados/enderecos/master/data/{concelho}.csv"
OUT_PATH = Path(__file__).parent.parent / "data" / "postcode_centroids.csv"


def fetch_concelho(concelho: str) -> pd.DataFrame | None:
    url = RAW_URL.format(concelho=concelho)
    resp = requests.get(url, timeout=30)
    if resp.status_code == 404:
        print(f"  SKIP {concelho} — 404")
        return None
    resp.raise_for_status()
    df = pd.read_csv(StringIO(resp.text))
    df["concelho"] = concelho
    print(f"  OK   {concelho} — {len(df):,} rows")
    return df


def main():
    frames = []
    for concelho in CONCELHOS:
        df = fetch_concelho(concelho)
        if df is not None:
            frames.append(df)

    if not frames:
        raise RuntimeError("No data downloaded — check network / repo URLs")

    raw = pd.concat(frames, ignore_index=True)
    print(f"\nTotal raw rows: {len(raw):,}")

    # Normalise column names (repo uses lowercase)
    raw.columns = raw.columns.str.strip().str.lower()

    # Rename lon/lat columns to longitude/latitude for consistency
    raw = raw.rename(columns={"lon": "longitude", "lat": "latitude"})

    # Drop rows with missing postcode or coordinates
    raw = raw.dropna(subset=["postcode", "latitude", "longitude"])

    # Normalise postcode to NNNN-NNN (source data uses both NNNN-NNN and NNNN NNN)
    raw["postcode"] = (
        raw["postcode"].astype(str)
        .str.strip()
        .str.replace(r"^(\d{4})[- ](\d{3})$", r"\1-\2", regex=True)
    )
    # Drop rows that didn't match the expected format
    raw = raw[raw["postcode"].str.match(r"^\d{4}-\d{3}$")]

    # Convert coordinates to numeric, drop bad rows
    raw["latitude"] = pd.to_numeric(raw["latitude"], errors="coerce")
    raw["longitude"] = pd.to_numeric(raw["longitude"], errors="coerce")
    raw = raw.dropna(subset=["latitude", "longitude"])

    # Filter to plausible Greater Lisbon bounding box
    raw = raw[
        (raw["latitude"].between(37.8, 39.4)) &
        (raw["longitude"].between(-9.6, -8.5))
    ]

    # Keep one row per 7-digit postcode (source may have duplicates; take mean coords)
    centroids = (
        raw.groupby("postcode")
        .agg(
            lat=("latitude", "mean"),
            lng=("longitude", "mean"),
            concelho=("concelho", "first"),
        )
        .reset_index()
    )

    centroids = centroids.sort_values("postcode").reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    centroids.to_csv(OUT_PATH, index=False)
    print(f"\nWrote {len(centroids)} postcode centroids -> {OUT_PATH}")


if __name__ == "__main__":
    main()
