"""Tests for the parts where a mistake would be easy to miss.

Usage:  python -m pytest

pytest runs every function whose name starts with test_. `assert` means "this must be true":
if it isn't, the test fails and pytest shows you why. The tests use small made-up data, never the real files.
"""
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from geo import haversine_km
from load_deals import is_same_deal, merge
from load_sites import build_address, clean_postcode
from models import Deal
from pipeline import STEPS, missing_files
from score_sites import NO_VAN_ACCESS, WEIGHTS, add_part_scores, combine
from site_features import features_for

LETTING = {"deal_type": "letting", "status": "completed", "address_text": "Unit 2, Origin, Park Royal",
           "size_sqft": 36_015, "rent_psf": 15.0, "deal_month": "2017-11", "page": 1, "source_quote": "Unit 2, Origin"}


def make_sites(**changes):
    """Return two made-up warehouses. They are the same, except for the changes you give for the second one."""
    first = {"pop_10km": 1_000_000, "area_price": 120.0, "floor_area_sqm": 1_000.0}
    return pd.DataFrame([first, {**first, **changes}])


def scores_for(sites):
    """Return the last-mile score of each made-up warehouse."""
    add_part_scores(sites)
    return combine(sites, WEIGHTS).tolist()


# ---------- Distance ----------

def test_distance_from_london_to_paris():
    assert haversine_km(51.5074, -0.1278, 48.8566, 2.3522) == pytest.approx(343.6, abs=0.5)


def test_distance_is_the_same_in_both_directions():
    #   Check that A to B gives the same distance as B to A. Use A = (51.5, -0.1) and B = (51.6, 0.2).
    #   Hint: the shape is `assert first == pytest.approx(second)`.
    #   Hint: the first call is haversine_km(51.5, -0.1, 51.6, 0.2). In the second call, swap the two points.
    #   Hint: approx allows a tiny rounding difference, which computers often make with decimals.
    assert haversine_km(51.5, -0.1, 51.6, 0.2) == pytest.approx(haversine_km(51.6, 0.2, 51.5, -0.1), abs=0.001)


# ---------- Cleaning the VOA list ----------

@pytest.mark.parametrize("messy, clean", [
    ("nw107qq", "NW10 7QQ"),
    ("  gu47   9du ", "GU47 9DU"),
    ("E16", None),
])
def test_postcodes_are_cleaned(messy, clean):
    assert clean_postcode(messy) == clean


def test_empty_address_parts_are_skipped():
    fields = [""] * 5 + ["UNIT 4", "", "", "", "ELDON WAY ", "", "LONDON"]
    assert build_address(fields) == "UNIT 4, ELDON WAY, LONDON"


# ---------- Deals ----------

def test_square_feet_become_square_metres():
    deal = Deal(**LETTING)
    assert deal.size_sqm == pytest.approx(3345.9)
    assert deal.rent_gbp_sqm_pa == pytest.approx(161.46)


def test_a_letting_without_rent_is_refused():
    with pytest.raises(ValidationError):
        Deal(**{**LETTING, "rent_psf": None})


def test_the_same_unit_let_again_later_is_a_new_deal():
    later = Deal(**{**LETTING, "deal_month": "2024-06", "rent_psf": 32.25})
    assert not is_same_deal(Deal(**LETTING), later)


def test_a_merged_deal_keeps_its_own_values_and_fills_the_gaps():
    first = Deal(**{**LETTING, "tenant": None})
    second = Deal(**{**LETTING, "tenant": "Example Ltd", "rent_psf": 15.1})
    merged = merge(first, second)
    assert merged.tenant == "Example Ltd"
    assert merged.rent_psf == 15.0


# ---------- Location and score ----------

def test_only_people_inside_the_circle_are_counted():
    # Three postcodes at about 0 km, 7 km and 111 km north of the warehouse, with 10, 20 and 40 residents.
    lats, lons = pd.Series([51.5, 51.563, 52.5]), pd.Series([0.0, 0.0, 0.0])
    people_5km, people_10km, people_20km, _ = features_for(51.5, 0.0, lats, lons, pd.Series([10, 20, 40]))
    assert (people_5km, people_10km, people_20km) == (10, 30, 30)


def test_the_weights_add_up_to_one():
    assert sum(WEIGHTS.values()) == pytest.approx(1)


def test_more_people_nearby_gives_a_higher_score():
    #   Check that the second warehouse scores higher than the first when it has 2,000,000 people nearby.
    #   Hint: two lines. First: first, second = scores_for(make_sites(pop_10km=2_000_000))
    #   Hint: then assert that second is bigger than first.
    first, second = scores_for(make_sites(pop_10km=2_000_000))
    assert second > first


def test_a_more_expensive_area_gives_a_lower_score():
    #   The same idea, but now the second warehouse is in an area with area_price=200.0, so it must score LOWER.
    #   Hint: copy your two lines from TODO 2, then change what is inside make_sites( ) and turn the > around.
    first, second = scores_for(make_sites(area_price=200.0))
    assert second < first


@pytest.mark.parametrize("address, left_out", [
    ("BST 133, HOUNDSDITCH, LONDON", True),
    ("1ST FLR UNIT 3, WHARFSIDE, WEMBLEY", True),
    ("UNIT 1, WEBSTER ROAD, LONDON", False),      # WEBSTER contains the letters BST, but isn't a basement
])
def test_sites_that_vans_cannot_reach_are_found(address, left_out):
    assert pd.Series([address]).str.contains(NO_VAN_ACCESS).item() == left_out


# ---------- Database and pipeline ----------

def test_the_database_refuses_a_negative_size():
    conn = sqlite3.connect(":memory:")            # a temporary database that never touches the real one
    conn.executescript(Path("sql/schema.sql").read_text(encoding="utf-8"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sites (voa_ref, address, borough, floor_area_sqm) VALUES ('1', 'A', 'Brent', -5)")
    conn.close()


def test_every_pipeline_script_exists():
    assert missing_files([Path("src") / script for script, _ in STEPS]) == []


def test_missing_files_are_reported(tmp_path):
    there, not_there = tmp_path / "a.txt", tmp_path / "b.txt"
    there.write_text("hello")
    assert missing_files([there, not_there]) == [not_there]
