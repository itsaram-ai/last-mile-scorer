"""Draw the quiet background of the public map: borough outlines, water and main roads.

Usage:  python src/open_basemap.py

What it does:
  1. Downloads the water and main roads around London from Overture Maps (mostly OpenStreetMap),
     and draws the boroughs from the postcodes in OS Code-Point Open.
  2. Simplifies the shapes, so the file stays small. Close up, the page shows OpenStreetMap's own street map instead.
  3. Writes docs/data/basemap.json.
It never opens data/scorer.db, where the licensed VOA data is.
"""
import numpy as np
import pyarrow.compute as pc
import shapely

from open_map import main_roads, write_json
from open_sites import BOROUGHS, EAST, NORTH, SOUTH, TO_METRES, WEST, NearestPostcode, fetch

# ---------- Settings ----------

SIMPLIFY = 0.0003                    # degrees, about 25 m: corners smaller than this are dropped
BOROUGH_SIMPLIFY = 120               # metres: smooths the zigzags between postcodes
MARGIN = 3_000                       # metres of postcodes to keep outside London, so the outer border is right
MIN_WATER = 0.00001                  # square degrees, about 8 hectares: smaller ponds are left out
LONDON_BOX = shapely.box(WEST, SOUTH, EAST, NORTH)


# ---------- The three layers ----------

def borough_shapes():
    """Return {borough: shape}, drawn from the postcodes.

    Overture's own borough outlines are very rough, so we make better ones: every spot belongs to the borough
    of its nearest postcode. That is close to the real border, but not exact, so it is only used for drawing.
    """
    postcodes = NearestPostcode()
    points, codes = postcodes.tree.data, postcodes.districts
    london = np.isin(codes, list(BOROUGHS))
    near = (points > points[london].min(axis=0) - MARGIN) & (points < points[london].max(axis=0) + MARGIN)
    points, first = np.unique(points[near.all(axis=1)], axis=0, return_index=True)
    codes = codes[near.all(axis=1)][first]

    cells = shapely.get_parts(shapely.voronoi_polygons(shapely.multipoints(points), ordered=True))
    shapes = [shapely.union_all(cells[codes == code]) for code in BOROUGHS]
    shapes = shapely.coverage_simplify(shapes, BOROUGH_SIMPLIFY)          # neighbours keep a shared border
    return dict(zip(BOROUGHS.values(), in_degrees(shapes)))


def in_degrees(shapes):
    """Convert shapes from metres back to longitude and latitude."""
    return shapely.transform(shapes, lambda xy: np.column_stack(TO_METRES.transform(xy[:, 0], xy[:, 1],
                                                                                    direction="INVERSE")))


def water_shapes():
    """Return the Thames and the larger lakes and reservoirs, as one shape."""
    water = fetch("water", "theme=base/type=water/", ["names", "subtype", "class", "geometry"],
                  pc.field("subtype") != "ocean")
    shapes = shapely.intersection(shapely.make_valid(water["shape"].values), LONDON_BOX)
    return shapely.simplify(shapely.union_all(shapes[shapely.area(shapes) > MIN_WATER]), SIMPLIFY / 2)


def road_lines(roads, road_class):
    """Return every road of one class, joined into lines that are as long as possible."""
    shapes = shapely.intersection(roads.loc[roads["class"] == road_class, "shape"].values, LONDON_BOX)
    return shapely.simplify(shapely.line_merge(shapely.union_all(shapes)), SIMPLIFY / 2)


# ---------- Write the file ----------

def corners(line):
    """Return [[lat, lon], ...] with 4 decimals, about 10 m. The map wants latitude first."""
    return [[round(lat, 4), round(lon, 4)] for lon, lat in shapely.get_coordinates(line)]


def outlines(shape):
    """Return the rings of a shape made of areas: outside edges and holes."""
    areas = [part for part in shapely.get_parts(shape) if part.geom_type == "Polygon"]
    return [corners(ring) for area in areas for ring in [area.exterior, *area.interiors]]


def main():
    print("Reading Overture Maps")
    roads = main_roads()
    content = {
        "boroughs": {name: outlines(shape) for name, shape in borough_shapes().items()},
        "water": outlines(water_shapes()),
    }
    for road_class in ("motorway", "trunk", "primary"):
        content[road_class] = [corners(line) for line in shapely.get_parts(road_lines(roads, road_class))]
    write_json("basemap.json", content)


if __name__ == "__main__":
    main()
