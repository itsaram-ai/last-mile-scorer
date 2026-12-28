"""Build the list of London warehouses for the public map, from open data only.

Usage:  python src/open_sites.py

What it does:
  1. Downloads the buildings, industrial land and named places around London from Overture Maps
     (mostly OpenStreetMap). The downloads are kept in data/raw/overture/, so the next run is quick.
  2. Keeps buildings of 200 m2 or more that are mapped as warehouses or industrial, or that stand on industrial land.
  3. Gives each one its nearest postcode and its borough, from OS Code-Point Open.
  4. Saves the result in data/open.db.
It never opens data/scorer.db, where the licensed VOA data is.
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from scipy.spatial import cKDTree

# ---------- Settings ----------

RELEASE = "2026-12-16.0"             # Overture publishes a new release every month and removes old ones after a while
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}"
DOWNLOAD_DIR = Path("data/raw/overture") / RELEASE
CODEPOINT_DIR = Path("data/raw/census/codepo_gb/Data/CSV")
DB_PATH = Path("data/open.db")
TABLE_SQL = Path("sql/open_schema.sql")

WEST, SOUTH, EAST, NORTH = -0.52, 51.28, 0.34, 51.70       # a box around London
MIN_SQM = 200                                              # same minimum as the private version
KINDS = {"warehouse": "Warehouse", "industrial": "Industrial building",
         "factory": "Industrial building", "manufacture": "Industrial building"}
ON_LAND = "On industrial land"       # OpenStreetMap doesn't say what the building is, but the land is industrial

# Industrial sites that could never become a delivery warehouse, found by words in the building or estate name.
NOT_A_WAREHOUSE = (r"sewage|water treatment|water recycling|pumping station|substation|power station|incinerator|gas works"
                   r"|transfer station|recycling|waste|bus garage|bus depot|railway|signal|transmitting|concrete|brewery"
                   r"|data cent(?:re|er)|equinix|telehouse|vantage|colt london")

NOT_A_ROAD = ("footway", "path", "steps", "cycleway", "pedestrian", "bridleway")

# What to download: our name -> (Overture folder, columns)
LAYERS = {
    "building": ("theme=buildings/type=building/", ["id", "names", "subtype", "class", "geometry"]),
    "land": ("theme=base/type=land_use/", ["names", "class", "geometry"]),
    "road": ("theme=transportation/type=segment/", ["names", "subtype", "class", "geometry"]),
    "place": ("theme=places/type=place/", ["names", "geometry"]),
}

BOROUGHS = {
    "E09000001": "City of London", "E09000002": "Barking and Dagenham", "E09000003": "Barnet", "E09000004": "Bexley",
    "E09000005": "Brent", "E09000006": "Bromley", "E09000007": "Camden", "E09000008": "Croydon",
    "E09000009": "Ealing", "E09000010": "Enfield", "E09000011": "Greenwich", "E09000012": "Hackney",
    "E09000013": "Hammersmith and Fulham", "E09000014": "Haringey", "E09000015": "Harrow", "E09000016": "Havering",
    "E09000017": "Hillingdon", "E09000018": "Hounslow", "E09000019": "Islington",
    "E09000020": "Kensington and Chelsea", "E09000021": "Kingston upon Thames", "E09000022": "Lambeth",
    "E09000023": "Lewisham", "E09000024": "Merton", "E09000025": "Newham", "E09000026": "Redbridge",
    "E09000027": "Richmond upon Thames", "E09000028": "Southwark", "E09000029": "Sutton",
    "E09000030": "Tower Hamlets", "E09000031": "Waltham Forest", "E09000032": "Wandsworth", "E09000033": "Westminster",
}

TO_METRES = Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)      # degrees -> British grid in metres


# ---------- Download ----------

def fetch(layer, folder, columns, only=None):
    """Return one Overture layer for the box around London. Downloads it only the first time.

    `only` can hold an extra condition, to download fewer rows.
    """
    path = DOWNLOAD_DIR / f"{layer}.parquet"
    if not path.exists():
        print(f"  downloading {layer} ...")
        cloud = fs.S3FileSystem(anonymous=True, region="us-west-2")
        # Every shape has a bounding box. We ask only for the shapes whose box touches ours.
        touches = ((pc.field("bbox", "xmin") < EAST) & (pc.field("bbox", "xmax") > WEST)
                   & (pc.field("bbox", "ymin") < NORTH) & (pc.field("bbox", "ymax") > SOUTH))
        if only is not None:
            touches = touches & only
        table = ds.dataset(f"{BUCKET}/{folder}", filesystem=cloud, format="parquet").to_table(columns, filter=touches)
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, path)
    rows = pd.read_parquet(path)
    rows["name"] = [names["primary"] if names else None for names in rows["names"]]
    rows["shape"] = shapely.from_wkb(rows["geometry"].values)
    return rows.drop(columns=["names", "geometry"])


def download(layer):
    """Return one of the LAYERS, ready to use."""
    rows = fetch(layer, *LAYERS[layer])
    if layer == "road":
        # This layer also has railways, rivers and footpaths. We only want named roads that vans can use.
        rows = rows[(rows["subtype"] == "road") & rows["name"].notna() & ~rows["class"].isin(NOT_A_ROAD)]
    return rows


def in_metres(shapes):
    """Convert shapes from degrees to metres, so that areas come out in m2."""
    return shapely.transform(shapes, lambda xy: np.column_stack(TO_METRES.transform(xy[:, 0], xy[:, 1])))


# ---------- Postcodes ----------

class NearestPostcode:
    """Finds the nearest postcode, and its borough code, for points in metres."""

    def __init__(self):
        files = sorted(CODEPOINT_DIR.glob("*.csv"))
        # Columns 0, 1, 2, 3 and 8: postcode, quality, easting, northing, district code.
        tables = [pd.read_csv(f, header=None, usecols=[0, 1, 2, 3, 8]) for f in files]
        rows = pd.concat(tables, ignore_index=True)
        rows.columns = ["postcode", "quality", "easting", "northing", "district"]
        rows = rows[rows["quality"] != 90]                  # 90 means "no position known"
        key = rows["postcode"].str.replace(" ", "")
        self.postcodes = (key.str[:-3] + " " + key.str[-3:]).to_numpy()      # always one space: 'NW10 7FW'
        self.districts = rows["district"].to_numpy()
        self.tree = cKDTree(rows[["easting", "northing"]].to_numpy())       # a KD-tree makes "nearest" quick

    def find(self, x, y):
        """Return two arrays: the nearest postcode and its district code."""
        _, position = self.tree.query(np.column_stack([x, y]))
        return self.postcodes[position], self.districts[position]


# ---------- Choose the buildings ----------

def pick_kind(building_class, subtype, on_industrial_land):
    """Return what kind of site a building is, or None if it isn't one we want."""
    if building_class in KINDS:
        return KINDS[building_class]
    if pd.isna(building_class) and pd.isna(subtype) and on_industrial_land:
        return ON_LAND                                      # shops, offices and homes on industrial land are left out
    return None


def add_names(sites, estates, middles, roads):
    """Give every building a name: its own, or its estate's, or else the nearest road's."""
    tree = shapely.STRtree(in_metres(roads["shape"].values))
    nearest_road = "Building near " + roads["name"].iloc[tree.nearest(middles)]
    names = sites["name"].fillna(pd.Series(estates, index=sites.index))
    sites["name"] = names.fillna(pd.Series(nearest_road.to_numpy(), index=sites.index))


def choose_sites(buildings, land, roads, postcodes):
    """Return one row per warehouse or industrial building in London."""
    shapes = in_metres(buildings["shape"].values)
    buildings["footprint_sqm"] = shapely.area(shapes).round(1)
    big = (buildings["footprint_sqm"] >= MIN_SQM).to_numpy()
    sites, middles = buildings[big].copy(), shapely.centroid(shapes[big])

    # Which industrial area is each building in? `land_row` stays -1 when it is in none.
    industrial = land[land["class"] == "industrial"].reset_index(drop=True)
    tree = shapely.STRtree(in_metres(shapely.make_valid(industrial["shape"].values)))
    building_row, area_row = tree.query(middles, predicate="within")
    land_row = np.full(len(sites), -1)
    land_row[building_row] = area_row

    sites["kind"] = [pick_kind(c, s, row >= 0) for c, s, row in zip(sites["class"], sites["subtype"], land_row)]
    estates = [industrial["name"][row] if row >= 0 else None for row in land_row]
    all_names = sites["name"].fillna("") + " / " + pd.Series(estates, index=sites.index).fillna("")
    unsuitable = all_names.str.contains(NOT_A_WAREHOUSE, case=False)
    add_names(sites, estates, middles, roads)
    sites["postcode"], district = postcodes.find(shapely.get_x(middles), shapely.get_y(middles))
    sites["borough"] = [BOROUGHS.get(code) for code in district]
    sites["lon"], sites["lat"] = TO_METRES.transform(shapely.get_x(middles), shapely.get_y(middles),
                                                     direction="INVERSE")
    wanted = sites["kind"].notna() & sites["borough"].notna()
    print(f"  left out {(wanted & unsuitable).sum():,} buildings such as sewage works, substations and data centres")
    return sites[wanted & ~unsuitable]


def named_places(layers, postcodes):
    """Return the position and postcode district of every named road, land area and place."""
    tables = []
    for place_type in ("road", "land", "place"):
        rows = layers[place_type]
        rows = rows[rows["name"].notna()]
        middles = shapely.centroid(rows["shape"].values)
        lon, lat = shapely.get_x(middles), shapely.get_y(middles)
        nearest, _ = postcodes.find(*TO_METRES.transform(lon, lat))
        tables.append(pd.DataFrame({"place_type": place_type, "name": rows["name"].values,
                                    "district": [p.split()[0] for p in nearest], "lat": lat, "lon": lon}))
    return pd.concat(tables)


# ---------- Save ----------

def save(sites, places):
    """Replace the contents of data/open.db."""
    site_columns = ["id", "name", "kind", "postcode", "borough", "footprint_sqm", "lat", "lon"]
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(TABLE_SQL.read_text(encoding="utf-8"))
    with conn:
        conn.execute("DELETE FROM open_sites")
        conn.execute("DELETE FROM open_places")
        conn.executemany("INSERT INTO open_sites VALUES (?, ?, ?, ?, ?, ?, ?, ?)", sites[site_columns].values.tolist())
        conn.executemany("INSERT INTO open_places VALUES (?, ?, ?, ?, ?)", places.values.tolist())
    conn.close()


def main():
    print(f"Reading Overture Maps {RELEASE}")
    layers = {layer: download(layer) for layer in LAYERS}
    print(f"  {len(layers['building']):,} buildings of every kind")
    postcodes = NearestPostcode()

    sites = choose_sites(layers["building"], layers["land"], layers["road"], postcodes)
    places = named_places(layers, postcodes)
    save(sites, places)
    print(f"Saved {len(sites):,} warehouses and industrial buildings in {sites['borough'].nunique()} boroughs")
    print(sites["kind"].value_counts().to_string(header=False))


if __name__ == "__main__":
    main()
