"""Test whether warehouses in better locations have higher rent estimates.

Usage:  python src/regression.py

What it does:
  1. Reads every warehouse with its rateable value (the VOA's estimate of yearly rent) and its location features.
  2. Fits a linear regression: rent estimate against location, size and type of building.
  3. Compares the VOA's estimates with our 25 real lettings, to see how far we can trust them.
Nothing is saved. It only prints results.
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from geo import haversine_km

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
MIN_RV, MAX_RV = 10, 500      # rateable value per m2 outside this range is an outlier (see DECISIONS.md, M2)
NEARBY_KM = 1                 # how close a warehouse must be to count as "near" a deal


# ---------- Step 1: get the data ready ----------

def building_type(description):
    """Turn the VOA's many descriptions into four groups."""
    for name in ("Warehouse", "Workshop", "Factory"):
        if description.startswith(name):
            return name
    return "Other"


def read_sites(conn):
    """Return one row per warehouse, with the columns the regression needs."""
    sites = pd.read_sql("""
        SELECT s.postcode, s.description, s.floor_area_sqm, s.rateable_value_gbp, s.lat, s.lon,
               f.pop_10km, f.km_to_centre
        FROM sites s
        JOIN site_features f ON f.site_id = s.site_id
        WHERE s.floor_area_sqm > 0 AND s.rateable_value_gbp > 0""", conn)
    #   Make a new column sites["rv_per_sqm"]: the rateable value divided by the floor area.
    #   Hint: pandas works on whole columns, so one line does all 13,900 rows: sites["a"] / sites["b"].
    sites["rv_per_sqm"] = sites["rateable_value_gbp"] / sites["floor_area_sqm"]

    sites = sites[sites["rv_per_sqm"].between(MIN_RV, MAX_RV)].copy()
    sites["log_rv"] = np.log(sites["rv_per_sqm"])
    sites["log_area"] = np.log(sites["floor_area_sqm"])
    #   Make a new column sites["pop_100k"]: people within 10 km, counted in groups of 100,000.
    #   Hint: divide pop_10km by 100_000. (Python lets you put _ in a number to make it easier to read.)
    sites["pop_100k"] = sites["pop_10km"] / 100_000
    sites["type"] = sites["description"].apply(building_type)
    return sites


# ---------- Step 2: the regression ----------

def fit(sites, location):
    """Fit the regression with one location column, 'pop_100k' or 'km_to_centre', and return the result."""
    #   Write the formula as an f-string: log_rv, then ~, then the location column, then log_area, then the type.
    #   Hint: the general shape is f"y ~ {x1} + x2 + C(x3)". C( ) tells statsmodels that a column holds groups, not numbers.
    #   Hint: for the type, use exactly C(type, Treatment('Warehouse')), so every type is compared with a warehouse.
    formula = f"log_rv ~ {location} + log_area + C(type, Treatment('Warehouse'))"
    groups = pd.factorize(sites["postcode"])[0]
    return smf.ols(formula, data=sites).fit(cov_type="cluster", cov_kwds={"groups": groups})


def percent(coefficient):
    """Turn a coefficient from a log model into a percentage change."""
    return (np.exp(coefficient) - 1) * 100


def print_effect(model, name, text):
    """Print one result in plain words, with its 95% range."""
    low, high = model.conf_int().loc[name]
    print(f"  {text}: {percent(model.params[name]):+.1f}%  (95% range {percent(low):+.1f}% to {percent(high):+.1f}%)")


# ---------- Step 3: compare with the real lettings ----------

def compare_with_deals(conn, sites):
    """Return the lettings with the median VOA value nearby, and real rent divided by that value."""
    deals = pd.read_sql("""
        SELECT d.address_text, d.deal_quarter, d.rent_gbp_sqm_pa, f.lat, f.lon
        FROM deals d
        JOIN deal_features f ON f.deal_id = d.deal_id
        WHERE d.deal_type = 'letting'""", conn)
    nearby_values = []
    for deal in deals.itertuples():
        distances = haversine_km(deal.lat, deal.lon, sites["lat"].to_numpy(), sites["lon"].to_numpy())
        nearby_values.append(sites.loc[distances <= NEARBY_KM, "rv_per_sqm"].median())
    deals["voa_nearby"] = nearby_values
    deals["ratio"] = deals["rent_gbp_sqm_pa"] / deals["voa_nearby"]
    deals["year"] = deals["deal_quarter"].str[:4]
    return deals


def main():
    conn = sqlite3.connect(DB_PATH)
    sites = read_sites(conn)
    print(f"{len(sites):,} warehouses in {sites['postcode'].nunique():,} postcodes")

    by_people = fit(sites, "pop_100k")
    by_distance = fit(sites, "km_to_centre")
    print("\nWhat changes the rent estimate per m2, with the other things held the same:")
    print_effect(by_people, "pop_100k", "100,000 more people within 10 km")
    print_effect(by_distance, "km_to_centre", "1 km further from the centre")
    for name in ("Workshop", "Factory"):
        print_effect(by_people, f"C(type, Treatment('Warehouse'))[T.{name}]", f"{name} instead of warehouse")
    print(f"  Twice the floor area: {(2 ** by_people.params['log_area'] - 1) * 100:+.1f}%")

    no_location = smf.ols("log_rv ~ log_area + C(type, Treatment('Warehouse'))", data=sites).fit()
    print("\nShare of the differences between warehouses that each model explains (R2):")
    print(f"  size and type only:     {no_location.rsquared:.1%}")
    print(f"  plus people in 10 km:   {by_people.rsquared:.1%}")
    print(f"  plus km to the centre:  {by_distance.rsquared:.1%}")

    deals = compare_with_deals(conn, sites)
    print("\nReal rent divided by the typical VOA value within 1 km (1.0 = the same):")
    for year, group in deals.groupby("year"):
        print(f"  {year}: {len(group)} lettings, median {group['ratio'].median():.2f}, "
              f"from {group['ratio'].min():.2f} to {group['ratio'].max():.2f}")
    conn.close()


if __name__ == "__main__":
    main()
