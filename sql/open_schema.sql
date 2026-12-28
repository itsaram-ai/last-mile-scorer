-- Tables of the open-data version. They live in data/open.db, a separate file from data/scorer.db,
-- so nothing from the licensed VOA list can end up on the public map by accident.

CREATE TABLE IF NOT EXISTS open_sites (
    building_id    TEXT    PRIMARY KEY,                  -- Overture Maps id
    name           TEXT    NOT NULL,                     -- its own name, or its estate's, or "Building near <road>"
    kind           TEXT    NOT NULL CHECK (kind IN ('Warehouse', 'Industrial building', 'On industrial land')),
    postcode       TEXT    NOT NULL,                     -- nearest postcode, not always the postal address
    borough        TEXT    NOT NULL,
    footprint_sqm  REAL    NOT NULL CHECK (footprint_sqm >= 200),  -- ground the building covers, not floor area
    lat            REAL    NOT NULL CHECK (lat BETWEEN 51.2 AND 51.8),
    lon            REAL    NOT NULL CHECK (lon BETWEEN -0.6 AND 0.4)
) STRICT;

CREATE TABLE IF NOT EXISTS open_places (                 -- named roads, estates and places, to position the deals
    place_type     TEXT    NOT NULL CHECK (place_type IN ('road', 'land', 'place')),
    name           TEXT    NOT NULL,
    district       TEXT    NOT NULL,                     -- first half of the nearest postcode, e.g. NW10
    lat            REAL    NOT NULL,
    lon            REAL    NOT NULL
) STRICT;
