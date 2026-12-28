-- site_features.sql: how good each warehouse's location is (used from M4). One row per site.
CREATE TABLE IF NOT EXISTS site_features (
    site_id      INTEGER PRIMARY KEY REFERENCES sites(site_id),
    pop_5km      INTEGER NOT NULL CHECK (pop_5km >= 0),        -- residents within 5 km, straight line
    pop_10km     INTEGER NOT NULL CHECK (pop_10km >= pop_5km),
    pop_20km     INTEGER NOT NULL CHECK (pop_20km >= pop_10km),
    km_to_centre REAL    NOT NULL CHECK (km_to_centre >= 0)    -- distance to Charing Cross
) STRICT;
