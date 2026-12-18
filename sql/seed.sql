-- seed.sql: 5 made-up rows per table, for practising queries. NOT real data.
PRAGMA foreign_keys = ON;

INSERT INTO sites (voa_ref, address, postcode, borough, description, floor_area_sqm, rateable_value_gbp, lat, lon) VALUES
    ('TEST-001', 'Unit 1, Abbey Road, Park Royal',   'NW10 7SS', 'Brent',   'WAREHOUSE AND PREMISES', 4200, 610000, 51.5310, -0.2600),
    ('TEST-002', 'Unit 4, Coronation Road',          'NW10 7PQ', 'Brent',   'WAREHOUSE AND PREMISES', 1800, 290000, 51.5290, -0.2700),
    ('TEST-003', 'Brimsdown Estate, Stockingswater', 'EN3 7PH',  'Enfield', 'WORKSHOP AND PREMISES',  2500, 260000, 51.6560, -0.0250),
    ('TEST-004', 'River Road Business Park',         'IG11 0DS', 'Barking and Dagenham', 'WAREHOUSE AND PREMISES', 9500, 980000, 51.5220, 0.1000),
    ('TEST-005', 'Purley Way, Croydon',              'CR0 4XL',  'Croydon', 'WAREHOUSE AND PREMISES', 3100, 340000, 51.3700, -0.1160);

INSERT INTO documents (source, title, doc_type, url, file_path, published_date, extracted_at) VALUES
    ('Savills',   'London Industrial Q3 2026 (made up)',  'market_report', NULL, 'data/raw/docs/savills_q3_2026.pdf',  '2026-10-15', '2026-12-18'),
    ('CBRE',      'London Logistics Q3 2026 (made up)',   'market_report', NULL, 'data/raw/docs/cbre_q3_2026.pdf',     '2026-10-20', '2026-12-18'),
    ('JLL',       'Greater London Industrial (made up)',  'market_report', NULL, 'data/raw/docs/jll_h2_2026.pdf',      '2026-11-01', NULL),
    ('EG News',   'Park Royal unit let (made up)',        'news',          NULL, 'data/raw/docs/eg_park_royal.pdf',    '2026-09-05', '2026-12-18'),
    ('Knight Frank', 'Logistics investment (made up)',    'market_report', NULL, 'data/raw/docs/kf_q3_2026.pdf',       '2026-10-30', '2026-12-18');

INSERT INTO deals (document_id, site_id, deal_type, address_text, borough, size_sqm, rent_gbp_sqm_pa, price_gbp, yield_pct, tenant, buyer, deal_quarter, source_quote) VALUES
    (1, 1,    'letting', 'Unit 1 Abbey Road, NW10',  'Brent',   4200, 290, NULL,     NULL, 'Parcel Co',  NULL,          '2026-Q3', 'Parcel Co took Unit 1 Abbey Road at £27 psf.'),
    (4, 2,    'letting', 'Coronation Rd, Park Royal','Brent',   1800, 310, NULL,     NULL, 'Food Box',   NULL,          '2026-Q3', 'Food Box signed at Coronation Road, £28.80 psf.'),
    (2, 3,    'letting', 'Brimsdown, Enfield',       'Enfield', 2500, 205, NULL,     NULL, 'Van Hire Ltd', NULL,        '2026-Q2', 'Van Hire Ltd let 27,000 sq ft in Brimsdown.'),
    (5, 4,    'sale',    'River Road, Barking',      'Barking and Dagenham', 9500, NULL, 42000000, 4.6, NULL, 'Big Fund LP', '2026-Q3', 'Big Fund LP bought River Road for £42m, 4.6% NIY.'),
    (2, NULL, 'sale',    'A multi-let estate in Hayes', 'Hillingdon', NULL, NULL, NULL,    5.1, NULL, NULL,         '2026-Q3', 'A Hayes multi-let estate traded at 5.1%.');
