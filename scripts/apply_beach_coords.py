"""
Apply proposed beach coordinates from data/beaches_proposed.csv.
Updates both data/beaches.csv and scripts/02_beaches.py.
Run only after reviewing the output of lookup_beach_coords.py.

Usage: python scripts/apply_beach_coords.py
"""

import re
import pandas as pd
from pathlib import Path

DATA_DIR      = Path(__file__).parent.parent / "data"
PROPOSED_PATH = DATA_DIR / "beaches_proposed.csv"
BEACHES_PATH  = DATA_DIR / "beaches.csv"
SCRIPT_PATH   = Path(__file__).parent / "02_beaches.py"


def update_csv(proposed: pd.DataFrame) -> None:
    out = proposed[["name", "lat", "lng", "zone", "notes"]].copy()
    out.to_csv(BEACHES_PATH, index=False)
    print(f"Updated {BEACHES_PATH}")


def update_script(proposed: pd.DataFrame) -> None:
    src = SCRIPT_PATH.read_text(encoding="utf-8")
    changes = 0
    for _, row in proposed.iterrows():
        # Match the tuple line for this beach name, e.g.:
        #   ("Praia do Guincho",          38.7270, -9.4735, "cascais",   ""),
        pattern = rf'(\("{re.escape(row["name"])}",\s+)(\d+\.\d+)(,\s+)(-\d+\.\d+)'
        replacement = rf'\g<1>{row["lat"]:.4f}\g<3>{row["lng"]:.4f}'
        new_src, n = re.subn(pattern, replacement, src)
        if n:
            src = new_src
            changes += n
        else:
            print(f"  WARNING: could not find '{row['name']}' in {SCRIPT_PATH.name}")
    SCRIPT_PATH.write_text(src, encoding="utf-8")
    print(f"Updated {SCRIPT_PATH} ({changes} coordinate pairs replaced)")


def main():
    if not PROPOSED_PATH.exists():
        print(f"ERROR: {PROPOSED_PATH} not found. Run lookup_beach_coords.py first.")
        return

    proposed = pd.read_csv(PROPOSED_PATH)
    not_found = proposed[~proposed["nominatim_found"]]
    if not not_found.empty:
        print("WARNING: the following beaches had no Nominatim result and kept their current coords:")
        for name in not_found["name"]:
            print(f"  {name}")
        print()

    update_csv(proposed)
    update_script(proposed)
    print("\nDone. Next steps:")
    print("  python scripts/03_routing.py      # ~40 min")
    print("  python scripts/04_voronoi_geojson.py")
    print("  python scripts/05_dissolve_tiers.py")
    print("  python scripts/build_frontend.py")


if __name__ == "__main__":
    main()
