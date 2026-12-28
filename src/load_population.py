"""Load the number of residents in every postcode around London into the `population` table.

Usage:  python src/load_population.py

What it does:
  1. Reads the Census 2021 file and adds up the residents of each postcode.
  2. Reads the position of every postcode from OS Code-Point Open.
  3. Joins the two, and counts how many people have no position.
  4. Converts map positions to latitude and longitude, and keeps London plus 20 km around it.
  5. Saves the result in data/scorer.db.
"""
import sqlite3
from pathlib import Path

import pandas as pd
from pyproj import Transformer

# ---------- Settings ----------

CENSUS_CSV = Path("data/raw/census/pcd_p001.csv")
CODEPOINT_DIR = Path("data/raw/census/codepo_gb/Data/CSV")
TABLE_SQL = Path("sql/population.sql")
DB_PATH = Path("data/scorer.db")

# London is about 51.28 to 51.70 north and -0.52 to 0.34 east. This box adds just over 20 km on every side,
# because a warehouse on the edge of London also serves people outside it.
MIN_LAT, MAX_LAT = 51.09, 51.89
MIN_LON, MAX_LON = -0.82, 0.64


# ---------- Read the two files ----------

def make_key(postcodes):
    """Write postcodes without spaces, so the two files match: 'AL1 1AG' -> 'AL11AG'."""
    return postcodes.str.replace(" ", "").str.upper()


def read_residents():
    """Return one row per postcode with its number of residents."""
    rows = pd.read_csv(CENSUS_CSV)                 # two rows per postcode: one for women, one for men
    rows["key"] = make_key(rows["Postcode"])
    # (1 line): add up `Count` for each `key`, and return the result.
    return rows.groupby("key", as_index=False)["Count"].sum()


def read_positions():
    """Return one row per postcode with its position on the national grid, in metres."""
    files = sorted(CODEPOINT_DIR.glob("*.csv"))    # one file per area: al.csv, br.csv, ...
    columns = ["postcode", "quality", "easting", "northing"]
    tables = [pd.read_csv(f, header=None, usecols=[0, 1, 2, 3], names=columns) for f in files]
    positions = pd.concat(tables, ignore_index=True)
    positions = positions[positions["quality"] != 90].copy()      # 90 means "no position known"
    positions["key"] = make_key(positions["postcode"])
    return positions


# ---------- Join, convert and save ----------

def join_files(residents, positions):
    """Join the two tables, and report how many people we can't place on the map."""
    # (1 line): join `residents` with `positions` on "key", keeping every row of `residents`. Call it `joined`.
    joined = residents.merge(positions, on="key", how="left")
    has_position = joined["easting"].notna()
    lost = joined.loc[~has_position, "Count"].sum()
    total = joined["Count"].sum()
    print(f"  {total:,} residents in {len(joined):,} postcodes")
    print(f"  {lost:,} residents ({lost / total:.2%}) are in postcodes with no position, and are left out")
    return joined[has_position].copy()


def add_lat_lon(table):
    """Convert national grid metres (EPSG:27700) to latitude and longitude (EPSG:4326)."""
    transformer = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
    table["lon"], table["lat"] = transformer.transform(table["easting"].values, table["northing"].values)
    return table


def keep_london_area(table):
    """Keep only the postcodes inside the box."""
    # (1 line): make `inside`, which is True where both lat and lon are inside the box.
    inside = (table["lat"].between(MIN_LAT, MAX_LAT) & table["lon"].between(MIN_LON, MAX_LON))
    return table[inside]


def save(table):
    """Replace the contents of the `population` table."""
    rows = table[["postcode", "Count", "lat", "lon"]].values.tolist()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(TABLE_SQL.read_text(encoding="utf-8"))
    with conn:
        conn.execute("DELETE FROM population")
        conn.executemany("INSERT INTO population (postcode, residents, lat, lon) VALUES (?, ?, ?, ?)", rows)
    n, people = conn.execute("SELECT COUNT(*), SUM(residents) FROM population").fetchone()
    conn.close()
    return n, people


def main():
    print("Reading the files")
    residents = read_residents()
    positions = read_positions()

    print("Joining them")
    joined = join_files(residents, positions)

    print("Keeping London and 20 km around it")
    nearby = keep_london_area(add_lat_lon(joined))
    n, people = save(nearby)
    print(f"  saved {n:,} postcodes with {people:,} residents")


if __name__ == "__main__":
    main()
