"""Score the open-data warehouses, position the deals, and write the files the public map reads.

Usage:  python src/open_map.py      (run src/open_sites.py first)

What it does:
  1. Counts the people living within 5, 10 and 20 km of each building (Census 2021).
  2. Scores each building from 0 to 100: people nearby 80%, size 20%.
  3. Finds the position of each deal in open_data/deals.csv from the name of its road or estate.
  4. Measures how far each building is from a motorway or trunk road.
  5. Adds up the residents in small squares, so the page can count the people around any point.
  6. Writes sites.json, deals.json and people.json in docs/data/. The page in docs/ reads these files,
     and basemap.json from src/open_basemap.py.
It never opens data/scorer.db, where the licensed VOA data is.
"""
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import shapely

from load_population import add_lat_lon, join_files, keep_london_area, read_positions, read_residents
from open_sites import RELEASE, fetch, in_metres
from score_sites import add_part_scores, combine
from site_features import features_for

# ---------- Settings ----------

DB_PATH = Path("data/open.db")
DEALS_CSV = Path("open_data/deals.csv")
OUTPUT_DIR = Path("docs/data")

# The private score is people 60, price of the area 25, size 15. There is no open price for each building,
# so price is left out, and people and size keep the same balance: 60 to 15 is the same as 80 to 20.
WEIGHTS = {"people_score": 0.80, "size_score": 0.20}
SQUARE_LAT, SQUARE_LON = 0.0045, 0.0072      # both are about 500 m in London


# ---------- Score ----------

def read_population():
    """Return the residents and position of every postcode in and around London."""
    return keep_london_area(add_lat_lon(join_files(read_residents(), read_positions())))


def add_people(sites, population):
    """Add the people within 5, 10 and 20 km, and the distance to Charing Cross."""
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


def main_roads():
    """Return motorways, trunk roads (such as the A40 and A406) and primary roads."""
    return fetch("main_road", "theme=transportation/type=segment/", ["names", "class", "geometry"],
                 pc.field("class").isin(["motorway", "trunk", "primary"]))


def add_main_road(sites):
    """Add the straight-line distance in km to the nearest motorway or trunk road, such as the A40."""
    roads = main_roads()
    big = in_metres(roads.loc[roads["class"].isin(["motorway", "trunk"]), "shape"].values)
    points = in_metres(shapely.points(sites["lon"], sites["lat"]))
    _, metres = shapely.STRtree(big).query_nearest(points, return_distance=True, all_matches=False)
    sites["main_road_km"] = (metres / 1000).round(2)


def people_squares(population):
    """Add up the residents in squares of about 500 m. Returns one long list: lat, lon, people, lat, lon, people...

    Each square is placed at the average position of its residents. Positions are whole numbers
    (degrees times 10,000) to keep the file small.
    """
    square = [np.floor(population["lat"] / SQUARE_LAT), np.floor(population["lon"] / SQUARE_LON)]
    weighted = pd.DataFrame({"lat": population["lat"] * population["Count"],
                             "lon": population["lon"] * population["Count"], "people": population["Count"]})
    squares = weighted.groupby(square).sum()
    squares = squares[squares["people"] > 0]
    for column in ("lat", "lon"):
        squares[column] = squares[column] / squares["people"] * 10_000
    return squares.round().astype(int).to_numpy().ravel().tolist()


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


def write_files(sites, deals, squares):
    """Write the data files. Column names are written once, to keep the files small."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    columns = ["rank", "score", "name", "kind", "postcode", "borough", "footprint_sqm", "pop_5km", "pop_10km", "pop_20km",
               "km_to_centre", "main_road_km", "lat", "lon"]
    table = sites[columns].copy()
    whole = ["footprint_sqm", "pop_5km", "pop_10km", "pop_20km"]
    table[whole] = table[whole].round().astype(int)
    table[["lat", "lon"]] = table[["lat", "lon"]].round(5)
    write_json("sites.json", {"release": RELEASE, "columns": columns, "rows": table.astype(object).values.tolist()})
    write_json("deals.json", json.loads(deals.to_json(orient="records")))
    write_json("people.json", squares)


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
    population = read_population()
    add_people(sites, population)
    add_main_road(sites)
    sites = score(sites)
    deals = read_deals(places)
    print(f"Scored {len(sites):,} buildings and placed {len(deals)} deals")
    write_files(sites, deals, people_squares(population))
    print_summary(sites)


if __name__ == "__main__":
    main()
