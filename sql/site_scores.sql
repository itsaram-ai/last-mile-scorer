-- site_scores.sql: the last-mile score of each warehouse (used from M5). One row per scored site.
CREATE TABLE IF NOT EXISTS site_scores (
    site_id         INTEGER PRIMARY KEY REFERENCES sites(site_id),
    people_score    REAL    NOT NULL CHECK (people_score BETWEEN 0 AND 1),  -- 1 = most people within 10 km
    price_score     REAL    NOT NULL CHECK (price_score BETWEEN 0 AND 1),   -- 1 = area with the lowest rent estimates
    size_score      REAL    NOT NULL CHECK (size_score BETWEEN 0 AND 1),    -- 1 = 5,000 m2 or more
    last_mile_score REAL    NOT NULL CHECK (last_mile_score BETWEEN 0 AND 100),
    score_rank      INTEGER NOT NULL CHECK (score_rank >= 1)                -- 1 = best
) STRICT;
