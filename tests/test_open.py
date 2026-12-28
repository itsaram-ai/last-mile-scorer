"""Tests for the open-data version, above all that nothing from the licensed VOA list can reach the public map.

Usage:  python -m pytest

They read the files that are published in this repo, so they need no downloads.
"""
import ast
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import open_map
import open_sites
from geo import haversine_km

SITE_COLUMNS = ["rank", "score", "name", "kind", "postcode", "borough", "footprint_sqm", "pop_5km", "pop_10km", "pop_20km",
                "km_to_centre", "main_road_km", "lat", "lon"]
DEAL_COLUMNS = {"deal_type", "address", "size_sqm", "rent_gbp_sqm_pa", "price_gbp", "yield_pct", "quarter", "source",
                "document", "url", "place_name", "place_type", "district", "precision", "lat", "lon"}


@pytest.fixture(scope="module")
def sites():
    """The buildings exactly as the public map gets them."""
    content = json.loads(Path("docs/data/sites.json").read_text(encoding="utf-8"))
    return pd.DataFrame(content["rows"], columns=content["columns"])


@pytest.fixture(scope="module")
def deals():
    return json.loads(Path("docs/data/deals.json").read_text(encoding="utf-8"))


# ---------- No VOA data on the public map ----------

def test_public_files_have_only_the_columns_we_expect(sites, deals):
    assert list(sites.columns) == SITE_COLUMNS          # a new column, such as rateable value, would fail here
    assert all(set(deal) == DEAL_COLUMNS for deal in deals)


def test_docs_folder_holds_only_the_page_and_its_data_files():
    files = {path.relative_to("docs").as_posix() for path in Path("docs").rglob("*") if path.is_file()}
    assert files == {"index.html", "map.js", "style.css", "preview.png", "data/sites.json", "data/deals.json",
                     "data/people.json", "data/basemap.json", "vendor/leaflet.js", "vendor/leaflet.css",
                     "vendor/leaflet-LICENSE.txt", "vendor/overpass.woff2", "vendor/overpass-LICENSE.txt"}


@pytest.mark.parametrize("script", ["src/open_sites.py", "src/open_map.py", "src/open_basemap.py"])
def test_open_scripts_never_use_the_private_files(script):
    code = ast.parse(Path(script).read_text(encoding="utf-8"))
    code.body = code.body[1:]                           # leave out the description at the top, which mentions them
    text = ast.unparse(code)
    for private in ("scorer.db", "data/raw/voa", "data/clean", "deal_locations", "london_sites"):
        assert private not in text


def test_open_database_is_a_different_file():
    assert open_map.DB_PATH == open_sites.DB_PATH == Path("data/open.db")


def test_no_private_file_is_in_git():
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    assert tracked
    private = [f for f in tracked if f.endswith(".db") or f.startswith(("data/raw", "data/clean", "data/cache"))]
    assert private == []


# ---------- The buildings ----------

@pytest.mark.parametrize("building_class, subtype, on_land, expected", [
    ("warehouse", "commercial", False, "Warehouse"),
    ("industrial", "industrial", False, "Industrial building"),
    (None, None, True, "On industrial land"),
    (None, None, False, None),                          # any ordinary building
    ("office", "commercial", True, None),               # an office on industrial land isn't a warehouse
    (float("nan"), float("nan"), True, "On industrial land"),      # pandas writes "empty" as nan
])
def test_pick_kind(building_class, subtype, on_land, expected):
    assert open_sites.pick_kind(building_class, subtype, on_land) == expected


def test_published_buildings_make_sense(sites):
    assert len(sites) > 5_000
    assert sites["borough"].nunique() == 33
    assert sites["footprint_sqm"].min() >= 200
    assert sites["score"].between(0, 100).all()
    assert sites["rank"].tolist() == list(range(1, len(sites) + 1))
    assert sites["score"].is_monotonic_decreasing
    unsuitable = sites["name"].str.contains(open_sites.NOT_A_WAREHOUSE, case=False)
    near_road = sites["name"].str.startswith("Building near")        # a road can be called "Railway Approach"
    assert not (unsuitable & ~near_road).any()


def test_people_squares_match_the_exact_counts(sites):
    """The page counts people from 500 m squares. Around real buildings that must be close to the exact number."""
    squares = np.array(json.loads(Path("docs/data/people.json").read_text(encoding="utf-8"))).reshape(-1, 3)
    for site in sites.iloc[::400].itertuples():
        distance = haversine_km(site.lat, site.lon, squares[:, 0] / 10_000, squares[:, 1] / 10_000)
        assert squares[distance <= 10, 2].sum() == pytest.approx(site.pop_10km, rel=0.03)


def test_people_squares_keep_everyone():
    population = pd.DataFrame({"lat": [51.5000, 51.5001, 51.6], "lon": [-0.1, -0.1, 0.1], "Count": [10, 30, 5]})
    squares = np.array(open_map.people_squares(population)).reshape(-1, 3)
    assert sorted(squares[:, 2]) == [5, 40]


def test_every_borough_has_an_outline(sites):
    basemap = json.loads(Path("docs/data/basemap.json").read_text(encoding="utf-8"))
    assert set(basemap) == {"boroughs", "water", "motorway", "trunk", "primary"}
    assert set(basemap["boroughs"]) == set(sites["borough"])


# ---------- The score ----------

def test_open_weights_add_up_and_keep_the_private_balance():
    assert sum(open_map.WEIGHTS.values()) == pytest.approx(1)
    assert open_map.WEIGHTS["people_score"] / open_map.WEIGHTS["size_score"] == pytest.approx(0.60 / 0.15)


def test_more_people_and_bigger_buildings_score_higher():
    made_up = pd.DataFrame({"name": ["few people", "small", "best"], "pop_10km": [1_000_000, 2_000_000, 2_000_000],
                            "footprint_sqm": [5_000.0, 200.0, 5_000.0]})
    scores = open_map.score(made_up).set_index("name")["score"]
    assert scores["best"] > scores["small"]
    assert scores["best"] > scores["few people"]


# ---------- The deals ----------

def test_position_of_uses_the_right_district():
    places = pd.DataFrame([("road", "Dukes Road", "W3", 51.52, -0.28), ("road", "Dukes Road", "E6", 51.53, 0.06)],
                          columns=["place_type", "name", "district", "lat", "lon"])
    assert open_map.position_of(places, "Dukes Road", "road", "W3") == (51.52, -0.28)
    with pytest.raises(ValueError):
        open_map.position_of(places, "Dukes Road", "road", "SE1")


def test_every_deal_is_on_the_map_with_a_source(deals):
    assert len(deals) == 37
    for deal in deals:
        assert haversine_km(51.5073, -0.1276, deal["lat"], deal["lon"]) < 35
        assert deal["url"].startswith("https://")
        assert deal["rent_gbp_sqm_pa"] or deal["price_gbp"]
