"""Score the open-data warehouses, position the deals, and write the files the public map reads.

Usage:  python src/open_map.py      (run src/open_sites.py first)

What it does:
  1. Counts the people living within 5, 10 and 20 km of each building (Census 2021).
  2. Scores each building from 0 to 100: people nearby 80%, size 20%.
  3. Finds the position of each deal in open_data/deals.csv from the name of its road or estate.
  4. Writes docs/data/sites.json and docs/data/deals.json. The page in docs/ reads only these two files.
It never opens data/scorer.db, where the licensed VOA data is.
"""
import json
import sqlite3
from pathlib import Path

import pandas as pd

from load_population import add_lat_lon, join_files, keep_london_area, read_positions, read_residents
from open_sites import RELEASE
from score_sites import add_part_scores, combine
from site_features import features_for

# ---------- Settings ----------

DB_PATH = Path("data/open.db")
DEALS_CSV = Path("open_data/deals.csv")
OUTPUT_DIR = Path("docs/data")

# The private score is people 60, price of the area 25, size 15. There is no open price for each building,
# so price is left out, and people and size keep the same balance: 60 to 15 is the same as 80 to 20.
WEIGHTS = {"people_score": 0.80, "size_score": 0.20}


# ---------- Score ----------

def add_people(sites):
    """Add the people within 5, 10 and 20 km, and the distance to Charing Cross."""
    population = keep_london_area(add_lat_lon(join_files(read_residents(), read_positions())))
    lats, lons, residents = (population[c].to_numpy() for c in ("lat", "lon", "Count"))

    # Buildings within about 100 m of each other share one calculation: it saves time,
    # and 100 m makes almost no difference to a 10 km circle.
    spots = list(zip(sites["lat"].round(3), sites["lon"].round(3)))
    features = {spot: features_for(*spot, lats, lons, residents) for spot in set(spots)}
    columns = ["pop_5km", "pop_10km", "pop_20km", "km_to_centre"]
    sites[columns] = [features[spot] for spot in spots]


def score(sites):
    """Add the score and the rank, with the same functions as the private version."""
    sites["floor_area_sqm"] = sites["footprint_sqm"]       # here "size" is the ground the building covers
    sites["area_price"] = 0.0                              # not known; its weight is zero
    add_part_scores(sites)
    sites["score"] = combine(sites, WEIGHTS).round(1)
    sites["rank"] = sites["score"].rank(ascending=False, method="first").astype(int)
    return sites.sort_values("rank")


# ---------- Deals ----------

def position_of(places, name, place_type, district):
    """Return (lat, lon) of a named road or estate in one postcode district.

    A road is drawn in many short pieces, so we take the piece closest to the middle of them all.
    """
    pieces = places[(places["name"] == name) & (places["place_type"] == place_type) & (places["district"] == district)]
    if pieces.empty:
        raise ValueError(f"No {place_type} called {name!r} in {district}")
    middle = pieces[["lat", "lon"]].median()
    nearest = ((pieces[["lat", "lon"]] - middle) ** 2).sum(axis=1).to_numpy().argmin()
    return tuple(pieces[["lat", "lon"]].iloc[nearest].round(5))


def read_deals(places):
    """Return the deals with a position each."""
    deals = pd.read_csv(DEALS_CSV, sep="|")
    deals[["lat", "lon"]] = [position_of(places, d.place_name, d.place_type, d.district) for d in deals.itertuples()]
    return deals


# ---------- Write the files for the page ----------

def write_json(name, content):
    """Save one file for the page, without spaces so it downloads quickly."""
    path = OUTPUT_DIR / name
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"  {path.as_posix()}: {path.stat().st_size / 1024:,.0f} KB")


def write_files(sites, deals):
    """Write the two data files. Column names are written once, to keep the files small."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    columns = ["rank", "score", "name", "kind", "postcode", "borough", "footprint_sqm", "pop_10km", "km_to_centre",
               "lat", "lon"]
    table = sites[columns].copy()
    table[["footprint_sqm", "pop_10km"]] = table[["footprint_sqm", "pop_10km"]].round().astype(int)
    table[["lat", "lon"]] = table[["lat", "lon"]].round(5)
    write_json("sites.json", {"release": RELEASE, "columns": columns, "rows": table.astype(object).values.tolist()})
    write_json("deals.json", json.loads(deals.to_json(orient="records")))


def print_summary(sites):
    """Print the top 15 and the best boroughs, so we can check that they make sense."""
    print(f"\n{'rank':>4} {'score':>6}  {'name':<40} {'postcode':<9} {'borough':<22} {'m2':>7} {'people 10 km':>13}")
    for s in sites.head(15).itertuples():
        print(f"{s.rank:>4} {s.score:>6.1f}  {s.name[:40]:<40} {s.postcode:<9} {s.borough[:22]:<22} "
              f"{s.footprint_sqm:>7,.0f} {s.pop_10km:>13,.0f}")
    top_tenth = sites.head(len(sites) // 10)
    print(f"\nBoroughs with the most sites in the top 10% ({len(top_tenth):,} sites):")
    for borough, count in top_tenth["borough"].value_counts().head(8).items():
        print(f"  {borough:<24} {count:>4} of {(sites['borough'] == borough).sum():,}")


def main():
    conn = sqlite3.connect(DB_PATH)
    sites = pd.read_sql("SELECT * FROM open_sites", conn)
    places = pd.read_sql("SELECT * FROM open_places", conn)
    conn.close()

    print(f"Counting people near {len(sites):,} buildings (this takes a minute or two)")
    add_people(sites)
    sites = score(sites)
    deals = read_deals(places)
    print(f"Scored {len(sites):,} buildings and placed {len(deals)} deals")
    write_files(sites, deals)
    print_summary(sites)


if __name__ == "__main__":
    main()
