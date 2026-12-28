"""Work out how many people live near each warehouse, and how far it is from central London.

Usage:  python src/site_features.py

What it does:
  1. Lists every different warehouse location (many warehouses share a postcode).
  2. For each location, adds up the residents within 5, 10 and 20 km.
  3. Saves the result for every warehouse in the `site_features` table.
It takes about a minute, because it measures more than a billion distances.
"""
import sqlite3
from pathlib import Path

import numpy as np

from geo import haversine_km

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
TABLE_SQL = Path("sql/site_features.sql")
RADII_KM = (5, 10, 20)
CENTRE = (51.5073, -0.1276)        # Charing Cross, the usual "centre of London"


# ---------- The main steps ----------

def read_locations(conn):
    """Return every different (lat, lon) in the `sites` table. Sites without coordinates are left out."""
    query = "SELECT DISTINCT lat, lon FROM sites WHERE lat IS NOT NULL"
    return conn.execute(query).fetchall()


def read_population(conn):
    """Return three numpy arrays of the same length: latitudes, longitudes and residents."""
    rows = conn.execute("SELECT lat, lon, residents FROM population").fetchall()
    lats, lons, residents = np.array(rows).T
    return lats, lons, residents


def features_for(lat, lon, pop_lats, pop_lons, residents):
    """Return [people within 5 km, within 10 km, within 20 km, km to the centre] for one location."""
    distances = haversine_km(lat, lon, pop_lats, pop_lons)       # one distance for every postcode
    result = []
    for radius in RADII_KM:
        people = residents[distances <= radius].sum()            # keep the close postcodes, add up their people
        result.append(int(people))
    km_to_centre = haversine_km(lat, lon, CENTRE[0], CENTRE[1])
    result.append(round(float(km_to_centre), 2))
    return result


def save(conn, features):
    """Replace the contents of `site_features`. `features` is {(lat, lon): [pop5, pop10, pop20, km]}."""
    sites = conn.execute("SELECT site_id, lat, lon FROM sites WHERE lat IS NOT NULL").fetchall()
    rows = [(site_id, *features[(lat, lon)]) for site_id, lat, lon in sites]
    conn.executescript(TABLE_SQL.read_text(encoding="utf-8"))
    with conn:
        conn.execute("DELETE FROM site_features")
        conn.executemany("INSERT INTO site_features VALUES (?, ?, ?, ?, ?)", rows)
    return len(rows)


def print_summary(conn):
    """Print the average for each borough, busiest first, so we can check that it makes sense."""
    rows = conn.execute("""
        SELECT s.borough, COUNT(*), AVG(f.pop_5km), AVG(f.pop_10km), AVG(f.pop_20km), AVG(f.km_to_centre)
        FROM site_features f
        JOIN sites s ON s.site_id = f.site_id
        GROUP BY s.borough
        ORDER BY AVG(f.pop_10km) DESC""").fetchall()
    print(f"\n{'borough':<26} {'sites':>6} {'5 km':>10} {'10 km':>10} {'20 km':>10} {'km to centre':>13}")
    for borough, n, p5, p10, p20, km in rows:
        print(f"{borough:<26} {n:>6,} {p5:>10,.0f} {p10:>10,.0f} {p20:>10,.0f} {km:>13.1f}")


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    locations = read_locations(conn)
    pop_lats, pop_lons, residents = read_population(conn)
    print(f"{len(locations):,} locations x {len(residents):,} postcodes")

    features = {}
    for i, (lat, lon) in enumerate(locations, start=1):
        features[(lat, lon)] = features_for(lat, lon, pop_lats, pop_lons, residents)
        if i % 500 == 0 or i == len(locations):
            print(f"  done {i:,} / {len(locations):,}")

    print(f"Saved features for {save(conn, features):,} sites")
    print_summary(conn)
    conn.close()


if __name__ == "__main__":
    main()
