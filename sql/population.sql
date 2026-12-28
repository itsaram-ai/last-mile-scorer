-- population.sql: one row per postcode in and around London (used from M4).
-- IF NOT EXISTS means it's safe to run this again: an existing table is left alone.
CREATE TABLE IF NOT EXISTS population (
    postcode  TEXT    PRIMARY KEY,
    residents INTEGER NOT NULL CHECK (residents >= 0),   -- Census 2021 usual residents
    lat       REAL    NOT NULL CHECK (lat BETWEEN 49 AND 61),
    lon       REAL    NOT NULL CHECK (lon BETWEEN -9 AND 2)
) STRICT;
