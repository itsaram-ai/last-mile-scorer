"""Data-quality checks on the `sites` table. Prints how many rows fail each rule, with examples.

Usage:  python src/checks.py

The database's CHECK constraints already block impossible values (negative areas, yields over 15%).
These checks look for values that are *possible* but *suspicious*, so a person can decide what to do.
"""
import sqlite3

DB_PATH = "data/scorer.db"

# Each check: (name, SQL that returns the failing rows). Every query returns the same 4 columns.
CHECKS = [
    ("no coordinates",
     "SELECT voa_ref, address, postcode, borough FROM sites WHERE lat IS NULL"),

    ("coordinates outside Greater London",
     # A rough box around Greater London. Anything outside is probably a wrong postcode.
     """SELECT voa_ref, address, postcode, borough FROM sites
        WHERE lat IS NOT NULL
          AND NOT (lat BETWEEN 51.28 AND 51.70 AND lon BETWEEN -0.52 AND 0.34)"""),

    ("no postcode",
     "SELECT voa_ref, address, postcode, borough FROM sites WHERE postcode IS NULL"),

    ("no rateable value",
     "SELECT voa_ref, address, postcode, borough FROM sites WHERE rateable_value_gbp IS NULL"),

    ("value per m2 under £10 or over £500",
     # Rateable value per m2 is roughly VOA's view of rent per m2. London industrial is
     # usually tens to low hundreds of pounds per m2, so values far outside that are worth a look.
     """SELECT voa_ref, address, postcode, borough FROM sites
        WHERE rateable_value_gbp IS NOT NULL
          AND (rateable_value_gbp * 1.0 / floor_area_sqm < 10
               OR rateable_value_gbp * 1.0 / floor_area_sqm > 500)"""),

    ("same address and size listed more than once",
     """SELECT voa_ref, address, postcode, borough FROM sites
        WHERE (address, floor_area_sqm) IN (
            SELECT address, floor_area_sqm FROM sites
            GROUP BY address, floor_area_sqm HAVING COUNT(*) > 1)"""),
]


def main():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0]
    print(f"Checking {total:,} sites\n")

    for name, sql in CHECKS:
        rows = conn.execute(sql).fetchall()
        share = len(rows) / total if total else 0
        status = "OK  " if not rows else "LOOK"
        print(f"[{status}] {name}: {len(rows):,} rows ({share:.1%})")
        for voa_ref, address, postcode, borough in rows[:3]:      # show a few examples
            print(f"         e.g. {voa_ref} | {address} | {postcode} | {borough}")

    # A quick summary of value per m2, to sanity-check the range used above.
    low, median_ish, high = conn.execute("""
        WITH v AS (SELECT rateable_value_gbp * 1.0 / floor_area_sqm AS per_sqm
                   FROM sites WHERE rateable_value_gbp IS NOT NULL ORDER BY per_sqm)
        SELECT MIN(per_sqm),
               (SELECT per_sqm FROM v LIMIT 1 OFFSET (SELECT COUNT(*) / 2 FROM v)),
               MAX(per_sqm)
        FROM v""").fetchone()
    print(f"\nRateable value per m2: min £{low:,.0f}, median £{median_ish:,.0f}, max £{high:,.0f}")
    conn.close()


if __name__ == "__main__":
    main()
