-- deal_features.sql: where each deal is, and how good that location is (used from M4). One row per deal.
CREATE TABLE IF NOT EXISTS deal_features (
    deal_id      INTEGER PRIMARY KEY REFERENCES deals(deal_id) ON DELETE CASCADE,  -- deal removed = this row goes too
    postcode     TEXT    NOT NULL,
    precision    TEXT    NOT NULL CHECK (precision IN ('unit', 'estate', 'street')),  -- how exact the position is
    lat          REAL    NOT NULL,
    lon          REAL    NOT NULL,
    pop_5km      INTEGER NOT NULL CHECK (pop_5km >= 0),        -- residents within 5 km, straight line
    pop_10km     INTEGER NOT NULL CHECK (pop_10km >= pop_5km),
    pop_20km     INTEGER NOT NULL CHECK (pop_20km >= pop_10km),
    km_to_centre REAL    NOT NULL CHECK (km_to_centre >= 0)    -- distance to Charing Cross
) STRICT;
