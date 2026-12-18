"""Load London warehouses from the VOA summary valuations file into the `sites` table.

Usage:  python src/load_sites.py

What it does:
  1. Reads the VOA file line by line, keeping only '01' lines (one per property).
  2. Keeps properties in London councils whose description looks industrial.
  3. Cleans each record (address, postcode, numbers).
  4. Saves a CSV copy in data/clean/ so you can inspect the result.
  5. Inserts or updates the rows in the `sites` table of data/scorer.db.
It prints how many records survive each step.
"""
import csv
import sqlite3
from collections import Counter
from pathlib import Path

# ---------- Settings: everything you might want to change lives here ----------

VOA_FILE = Path("data/raw/voa/uk-englandwales-ndr-2026-summaryvaluations-compiled-epoch-0005-baseline-csv.csv")
DB_PATH = Path("data/scorer.db")
CLEAN_CSV = Path("data/clean/london_sites.csv")

# London billing authority (council) codes: 5030 (City of London) to 5990 (Westminster), every 30.
LONDON_COUNCIL_CODES = {str(code) for code in range(5030, 5991, 30)}

# A description is kept if it contains any of these words (compared in upper case).
INDUSTRIAL_WORDS = ("WAREHOUSE", "WORKSHOP", "FACTORY", "DISTRIBUTION", "STORE AND PREMISES", "STORAGE DEPOT")
# ...but drop a description if it contains any of these (retail and car repair aren't logistics).
EXCLUDE_WORDS = ("RETAIL", "SUPERSTORE", "VEHICLE REPAIR")

# Units that mean "floor area in square metres". Anything else (e.g. counts of units) is skipped.
AREA_UNITS = {"GIA", "GEA", "NIA"}

# Ignore tiny units: a last-mile warehouse needs room for vans and racking.
MIN_AREA_SQM = 200

# Field positions in an '01' line, counted from 0 (the spec counts from 1, so subtract 1).
F_UARN = 2
F_COUNCIL_CODE = 3
F_ADDRESS_PARTS = range(5, 12)   # spec fields 6-12: number/name, 3 sub-street levels, street, district, town
F_POSTCODE = 13
F_DESCRIPTION = 15
F_AREA = 16
F_RATEABLE_VALUE = 19
F_COUNCIL_NAME = 21
F_UNIT = 27


# ---------- Small helper functions ----------

def to_float(text):
    """Turn '10.65' into 10.65. Return None for empty or broken values instead of crashing."""
    try:
        return float(text)
    except ValueError:
        return None


def clean_postcode(text):
    """'  gu47   9du ' -> 'GU47 9DU'. UK postcodes are an outward part and a 3-character inward part."""
    compact = text.replace(" ", "").upper()
    if len(compact) < 5:              # too short to be a real postcode
        return None
    return compact[:-3] + " " + compact[-3:]


def build_address(fields):
    """Join the non-empty address parts with commas."""
    parts = [fields[i].strip() for i in F_ADDRESS_PARTS]
    return ", ".join(p for p in parts if p)


# ---------- The main steps ----------

def read_records(path):
    """Yield each '01' line as a list of fields. Reads one line at a time, so memory stays small."""
    with open(path, encoding="latin-1") as f:      # latin-1 can read any byte, so it never crashes
        for line in f:
            if line.startswith("01*"):
                yield line.rstrip("\n").split("*")


def filter_and_clean(records, counts):
    """Keep London industrial properties and turn each into a clean dict for the database."""
    seen_uarns = set()
    for fields in records:
        counts["01 records read"] += 1

        if fields[F_COUNCIL_CODE] not in LONDON_COUNCIL_CODES:
            continue
        counts["in London"] += 1

        description = fields[F_DESCRIPTION].strip()
        if not any(word in description.upper() for word in INDUSTRIAL_WORDS):
            continue

        if any(word in description.upper() for word in EXCLUDE_WORDS):
            continue
        counts["industrial description"] += 1

        area = to_float(fields[F_AREA])
        if fields[F_UNIT].strip() not in AREA_UNITS or area is None:
            counts["dropped: area not in m2"] += 1
            continue
        if area < MIN_AREA_SQM:
            continue
        counts[f"at least {MIN_AREA_SQM} m2"] += 1

        uarn = fields[F_UARN].strip()
        if uarn in seen_uarns:                     # the same property should only appear once
            counts["dropped: duplicate UARN"] += 1
            continue
        seen_uarns.add(uarn)

        rateable_value = to_float(fields[F_RATEABLE_VALUE])
        counts["kept"] += 1
        yield {
            "voa_ref": uarn,
            "address": build_address(fields),
            "postcode": clean_postcode(fields[F_POSTCODE]),
            "borough": fields[F_COUNCIL_NAME].strip(),
            "description": description,
            "floor_area_sqm": area,
            "rateable_value_gbp": int(rateable_value) if rateable_value is not None else None,
        }


def save_csv(rows, path):
    """Write the cleaned rows to a CSV so you can open and check them (e.g. in VS Code or Excel)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def load_to_db(rows, db_path):
    """Insert rows into `sites`. If a voa_ref is already there, update it instead (an 'upsert'),
    so running the script twice never creates duplicates."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executemany(
        """
        INSERT INTO sites (voa_ref, address, postcode, borough, description, floor_area_sqm, rateable_value_gbp)
        VALUES (:voa_ref, :address, :postcode, :borough, :description, :floor_area_sqm, :rateable_value_gbp)
        ON CONFLICT (voa_ref) DO UPDATE SET
            address = excluded.address,
            postcode = excluded.postcode,
            borough = excluded.borough,
            description = excluded.description,
            floor_area_sqm = excluded.floor_area_sqm,
            rateable_value_gbp = excluded.rateable_value_gbp
        """,
        rows,
    )
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0]
    conn.close()
    return total


def main():
    counts = Counter()
    rows = list(filter_and_clean(read_records(VOA_FILE), counts))

    print("Records surviving each step:")
    for step, n in counts.items():
        print(f"  {step:<28} {n:>10,}")

    print("\nMost common descriptions kept:")
    for description, n in Counter(r["description"] for r in rows).most_common(10):
        print(f"  {n:>7,}  {description}")

    if not rows:
        print("\nNothing to load. Check the file path and the filters.")
        return

    save_csv(rows, CLEAN_CSV)
    total = load_to_db(rows, DB_PATH)
    print(f"\nSaved {len(rows):,} rows to {CLEAN_CSV}")
    print(f"`sites` table now holds {total:,} rows")


if __name__ == "__main__":
    main()
