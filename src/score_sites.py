"""Give every warehouse a last-mile score from 0 to 100, and rank them.

Usage:  python src/score_sites.py

What it does:
  1. Leaves out places vans can't use, such as basements and upper floors.
  2. Turns three facts into scores from 0 to 1: people nearby, price of the area and size.
  3. Combines them with weights into one score out of 100, and ranks the warehouses.
  4. Tries other weights, to see how much the top 100 depends on our choice.
  5. Saves the result in the `site_scores` table.
The weights are our own judgement, not something the data proved. Change them here and run again.
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from geo import haversine_km

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
TABLE_SQL = Path("sql/site_scores.sql")
MIN_RV, MAX_RV = 10, 500             # rateable value per m2 outside this range is an outlier (same as regression.py)
NEARBY_KM = 1                        # the price of an area is the median of all warehouses this close
# Addresses that show a van can't drive in: underground space (BST = basement), or an upper floor ("1ST FLR ...").
NO_VAN_ACCESS = r"\b(?:DEEP SHELTER|TUBE SHELTER|VAULTS?|UNDERGROUND|BASEMENT|BSMT|S?BST)|^\d(?:ST|ND|RD|TH) "
SMALL_SQM, LARGE_SQM = 200, 5_000    # size score is 0 at 200 m2 and 1 from 5,000 m2
WEIGHTS = {"people_score": 0.60, "price_score": 0.25, "size_score": 0.15}
OTHER_WEIGHTS = {
    "people only": {"people_score": 1.00, "price_score": 0.00, "size_score": 0.00},
    "more price": {"people_score": 0.45, "price_score": 0.40, "size_score": 0.15},
    "more size": {"people_score": 0.45, "price_score": 0.25, "size_score": 0.30},
}


# ---------- The main steps ----------

def read_sites(conn):
    """Return one row per warehouse that has a location, a size and a sensible rateable value."""
    sites = pd.read_sql("""
        SELECT s.site_id, s.address, s.postcode, s.borough, s.floor_area_sqm, s.lat, s.lon,
               s.rateable_value_gbp / s.floor_area_sqm AS rv_per_sqm, f.pop_10km
        FROM sites s
        JOIN site_features f ON f.site_id = s.site_id
        WHERE s.floor_area_sqm > 0 AND s.rateable_value_gbp > 0""", conn)
    sites = sites[sites["rv_per_sqm"].between(MIN_RV, MAX_RV)]
    no_access = sites["address"].str.contains(NO_VAN_ACCESS)
    print(f"Left out {no_access.sum()} sites in basements, underground or on upper floors")
    return sites[~no_access].copy()


def add_area_price(sites):
    """Add the typical rent estimate of the area: the median of every warehouse within NEARBY_KM."""
    lats, lons, values = (sites[column].to_numpy() for column in ("lat", "lon", "rv_per_sqm"))
    price = {}
    for lat, lon in set(zip(lats, lons)):                    # warehouses in one postcode share a position
        price[(lat, lon)] = np.median(values[haversine_km(lat, lon, lats, lons) <= NEARBY_KM])
    sites["area_price"] = [price[position] for position in zip(lats, lons)]


def add_part_scores(sites):
    """Add the three part scores. Each one goes from 0 (worst) to 1 (best)."""
    sites["people_score"] = sites["pop_10km"].rank(pct=True)
    #   Make sites["price_score"] in the same way from "area_price", but here a LOW value must get a HIGH score.
    #   Hint: copy the line above and change the two column names.
    #   Hint: rank(pct=True, ascending=False) turns the order around, so the cheapest gets 1.
    sites["price_score"] = sites["area_price"].rank(pct=True, ascending=False)
    log_size = np.log(sites["floor_area_sqm"].clip(SMALL_SQM, LARGE_SQM))
    sites["size_score"] = (log_size - np.log(SMALL_SQM)) / (np.log(LARGE_SQM) - np.log(SMALL_SQM))


def combine(sites, weights):
    """Return the score out of 100: each part score times its weight, added up."""
    total = 0
    for column, weight in weights.items():
        #   Add this part to `total`: the column of `sites` times its weight.
        #   Hint: `total += something` adds to total. The column is sites[column].
        total += sites[column] * weight
    return (total * 100).clip(0, 100)


def top_100_overlap(sites, weights):
    """Return how many of our top 100 stay in the top 100 when we use other weights."""
    ours = set(sites.nlargest(100, "last_mile_score")["site_id"])
    other_scores = combine(sites, weights)
    theirs = set(sites.loc[other_scores.nlargest(100).index, "site_id"])
    #   Return how many site ids are in both sets.
    #   Hint: `a & b` gives the items that two sets share, and len( ) counts them.
    return len(ours & theirs)


def save(conn, sites):
    """Replace the contents of `site_scores`."""
    columns = ["site_id", "people_score", "price_score", "size_score", "last_mile_score", "score_rank"]
    conn.executescript(TABLE_SQL.read_text(encoding="utf-8"))
    with conn:
        conn.execute("DELETE FROM site_scores")
        conn.executemany("INSERT INTO site_scores VALUES (?, ?, ?, ?, ?, ?)", sites[columns].values.tolist())


def print_summary(sites):
    """Print the top 15 warehouses and the boroughs with the most sites in the top 10%."""
    print(f"\n{'rank':>4} {'score':>6}  {'address':<58} {'borough':<20} {'m2':>7} {'area GBP/m2':>12}")
    for site in sites.nsmallest(15, "score_rank").itertuples():
        print(f"{site.score_rank:>4} {site.last_mile_score:>6.1f}  {site.address[:58]:<58} {site.borough[:20]:<20} "
              f"{site.floor_area_sqm:>7,.0f} {site.area_price:>12.0f}")

    top_tenth = sites[sites["score_rank"] <= len(sites) // 10]
    print(f"\nBoroughs with the most sites in the top 10% ({len(top_tenth):,} sites):")
    for borough, count in top_tenth["borough"].value_counts().head(8).items():
        print(f"  {borough:<24} {count:>4} of {(sites['borough'] == borough).sum():,}")


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    sites = read_sites(conn)
    add_area_price(sites)
    add_part_scores(sites)
    sites["last_mile_score"] = combine(sites, WEIGHTS)
    sites["score_rank"] = sites["last_mile_score"].rank(ascending=False, method="first").astype(int)
    save(conn, sites)
    print(f"Scored {len(sites):,} warehouses")
    print_summary(sites)

    print("\nHow many of our top 100 stay in the top 100 with other weights:")
    for name, weights in OTHER_WEIGHTS.items():
        print(f"  {name:<12} {top_100_overlap(sites, weights):>3}")
    conn.close()


if __name__ == "__main__":
    main()
