-- break_tests.sql: each INSERT below should FAIL. Run them one at a time and read the error.
PRAGMA foreign_keys = ON;

-- 1. Yield of 40%: CHECK constraint failed
INSERT INTO deals (document_id, deal_type, address_text, yield_pct, source_quote)
VALUES (1, 'sale', 'Test', 40, 'test');

-- 2. Letting with no rent: CHECK constraint failed
INSERT INTO deals (document_id, deal_type, address_text, source_quote)
VALUES (1, 'letting', 'Test', 'test');

-- 3. Deal pointing at a document that doesn't exist: FOREIGN KEY constraint failed
INSERT INTO deals (document_id, deal_type, address_text, rent_gbp_sqm_pa, source_quote)
VALUES (999, 'letting', 'Test', 200, 'test');

-- 4. Same VOA reference twice: UNIQUE constraint failed
INSERT INTO sites (voa_ref, address, borough) VALUES ('TEST-001', 'Dup', 'Brent');

-- 5. Text in a number column (STRICT): cannot store TEXT value in REAL column
INSERT INTO sites (voa_ref, address, borough, floor_area_sqm) VALUES ('TEST-999', 'X', 'Brent', 'big');

-- 6. Badly written date: CHECK constraint failed
INSERT INTO documents (source, title, doc_type, file_path, published_date)
VALUES ('X', 'X', 'news', 'x.pdf', '15/10/2026');
