"""Put the 37 deals on the map and work out the same location features as for the warehouses.

Usage:  python src/locate_deals.py

What it does:
  1. Reads data/clean/deal_locations.csv, which gives a postcode for each deal address.
  2. Takes the map position of that postcode from the `sites` table.
  3. Works out population and distance with the function from site_features.py.
  4. Saves one row per deal in the `deal_features` table.
Run it again after every load_deals.py, because loading replaces the deals.
"""
import csv
import sqlite3
from pathlib import Path

from site_features import features_for, read_population

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
TABLE_SQL = Path("sql/deal_features.sql")
LOCATIONS_CSV = Path("data/clean/deal_locations.csv")   # not in git: the postcodes come from the VOA list


# ---------- The main steps ----------

def read_locations(path):
    """Return {address: (postcode, precision)} from the '|' separated file."""
    locations = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="|"):
            # (1 line): Save this row in `locations`. The key is the address, the value is the pair (postcode, precision).
            #   Hint: `row` is a dictionary, so row["address"] gives the address. The other two columns are "postcode" and "precision".
            #   Hint: a pair is written with round brackets, like (a, b).
            locations[row["address"]] = (row["postcode"], row["precision"])
    return locations


def find_position(conn, postcode):
    """Return (lat, lon) for a postcode, or None if no warehouse in `sites` has it."""
    query = "SELECT lat, lon FROM sites WHERE postcode = ? AND lat IS NOT NULL LIMIT 1"
    # (1 line): Run `query` with the postcode in place of the ?, and return the first row.
    #   Hint: conn.execute(query, (value,)) fills in the ?. The comma matters: it makes a one-item tuple.
    #   Hint: .fetchone() gives one row, or None when there is no row. That is exactly what we want to return.
    return conn.execute(query, (postcode,)).fetchone()


def build_rows(conn, locations):
    """Return (rows for the table, addresses we could not place)."""
    pop_lats, pop_lons, residents = read_population(conn)
    rows, missing = [], []
    for deal_id, address in conn.execute("SELECT deal_id, address_text FROM deals").fetchall():
        postcode, precision = locations.get(address, (None, None))
        position = find_position(conn, postcode)
        # (1 line): If there is no position, add the address to `missing` and go on to the next deal.
        #   Hint: check with `if position is None:`. Two lines go inside it.
        #   Hint: list.append(x) adds to a list, and `continue` jumps to the next turn of the loop.
        if position is None:
            missing.append(address)
            continue
        lat, lon = position
        features = features_for(lat, lon, pop_lats, pop_lons, residents)
        rows.append((deal_id, postcode, precision, lat, lon, *features))
    return rows, missing


def save(conn, rows):
    """Replace the contents of `deal_features`."""
    conn.executescript(TABLE_SQL.read_text(encoding="utf-8"))
    with conn:
        conn.execute("DELETE FROM deal_features")
        conn.executemany("INSERT INTO deal_features VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def print_summary(conn):
    """Print every deal with its location, nearest to the centre first."""
    rows = conn.execute("""
        SELECT d.deal_type, d.address_text, f.postcode, f.precision, f.pop_10km, f.km_to_centre
        FROM deal_features f
        JOIN deals d ON d.deal_id = f.deal_id
        ORDER BY f.km_to_centre, d.deal_id""").fetchall()
    print(f"\n{'type':<8} {'address':<54} {'postcode':<9} {'precision':<9} {'10 km':>10} {'km':>6}")
    for deal_type, address, postcode, precision, pop_10km, km in rows:
        print(f"{deal_type:<8} {address:<54} {postcode:<9} {precision:<9} {pop_10km:>10,} {km:>6.1f}")


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    locations = read_locations(LOCATIONS_CSV)
    rows, missing = build_rows(conn, locations)
    save(conn, rows)
    print(f"Placed {len(rows)} deals, {len(missing)} without a position")
    for address in missing:
        print(f"  not placed: {address}")
    print_summary(conn)
    conn.close()


if __name__ == "__main__":
    main()
