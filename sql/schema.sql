-- schema.sql: the three core tables for the last-mile site scorer.
-- Run on a fresh database. To start over, delete data/scorer.db and run again.

PRAGMA foreign_keys = ON;   -- SQLite leaves foreign keys OFF unless you ask, on every connection

-- One row per warehouse in the VOA rating list (loaded in M2).
CREATE TABLE sites (
    site_id            INTEGER PRIMARY KEY,               -- our own ID, filled in by SQLite
    voa_ref            TEXT    NOT NULL UNIQUE,           -- VOA's property reference; stops duplicate loads
    address            TEXT    NOT NULL,
    postcode           TEXT,                              -- needed for geocoding
    borough            TEXT    NOT NULL,
    description        TEXT,                              -- VOA use label, e.g. 'WAREHOUSE AND PREMISES'
    floor_area_sqm     REAL    CHECK (floor_area_sqm > 0),
    rateable_value_gbp INTEGER CHECK (rateable_value_gbp >= 0),
    lat                REAL    CHECK (lat BETWEEN 49 AND 61),   -- inside the UK
    lon                REAL    CHECK (lon BETWEEN -9 AND 2)     -- empty until geocoded
) STRICT;

-- One row per agent report or news article that we feed to the LLM (M3).
CREATE TABLE documents (
    document_id    INTEGER PRIMARY KEY,
    source         TEXT NOT NULL,                         -- publisher, e.g. 'Savills'
    title          TEXT NOT NULL,
    doc_type       TEXT NOT NULL CHECK (doc_type IN ('market_report', 'news', 'brochure', 'appraisal')),
    url            TEXT,
    file_path      TEXT NOT NULL UNIQUE,                  -- same file can't be added twice
    published_date TEXT CHECK (published_date IS NULL OR date(published_date) IS published_date),  -- 'YYYY-MM-DD' only
    extracted_at   TEXT                                   -- empty = LLM hasn't read it yet
) STRICT;

-- One row per letting or sale found in a document.
CREATE TABLE deals (
    deal_id         INTEGER PRIMARY KEY,
    document_id     INTEGER NOT NULL REFERENCES documents(document_id),  -- must come from a document
    site_id         INTEGER REFERENCES sites(site_id),    -- empty when we can't match a VOA warehouse
    deal_type       TEXT    NOT NULL CHECK (deal_type IN ('letting', 'sale')),
    address_text    TEXT    NOT NULL,                     -- address exactly as the report wrote it
    borough         TEXT,
    size_sqm        REAL    CHECK (size_sqm > 0),
    rent_gbp_sqm_pa REAL    CHECK (rent_gbp_sqm_pa > 0),  -- rent per m2 per year (lettings)
    price_gbp       REAL    CHECK (price_gbp > 0),        -- sales
    yield_pct       REAL    CHECK (yield_pct BETWEEN 0 AND 15),  -- above 15% is almost surely an error
    tenant          TEXT,
    buyer           TEXT,
    deal_quarter    TEXT    CHECK (deal_quarter GLOB '[0-9][0-9][0-9][0-9]-Q[1-4]'),  -- e.g. '2026-Q3'
    source_quote    TEXT    NOT NULL,                     -- the sentence the deal came from
    -- A letting needs a rent; a sale needs a price or a yield.
    CHECK (
        (deal_type = 'letting' AND rent_gbp_sqm_pa IS NOT NULL)
        OR (deal_type = 'sale' AND (price_gbp IS NOT NULL OR yield_pct IS NOT NULL))
    )
) STRICT;

-- Indexes: make the common joins and filters fast.
CREATE INDEX idx_deals_document_id ON deals(document_id);
CREATE INDEX idx_deals_site_id     ON deals(site_id);
CREATE INDEX idx_sites_borough     ON sites(borough);
