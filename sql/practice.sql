-- practice.sql: 10 practice queries on the seed data.
-- Run them all with:  python src/run_sql.py sql/practice.sql
-- Each query starts with a "-- Qn:" line; the runner prints that line, then the result.

-- Q1: All sites in Brent, biggest first.  [WHERE, ORDER BY]
SELECT site_id, address, floor_area_sqm
FROM sites
WHERE borough = 'Brent'            -- keep only Brent rows
ORDER BY floor_area_sqm DESC;      -- DESC = biggest first (ASC is the default)

-- Q1a: All sites in every borough over 3,000 m², biggest first.  [WHERE, ORDER BY]
SELECT site_id, address, floor_area_sqm
FROM sites
WHERE floor_area_sqm > 3000
ORDER BY floor_area_sqm DESC;      -- DESC = biggest first (ASC is the default)

-- Q2: How many sites in each borough.  [GROUP BY, COUNT]
SELECT borough, COUNT(*) AS n_sites   -- COUNT(*) counts rows in each group
FROM sites
GROUP BY borough                      -- one output row per borough
ORDER BY n_sites DESC; 

-- Q3: Boroughs with more than one site.  [HAVING]
SELECT borough, COUNT(*) AS n_sites
FROM sites
GROUP BY borough
HAVING COUNT(*) > 1;               -- WHERE filters rows BEFORE grouping; HAVING filters groups AFTER

-- Q4: Average letting rent per borough, in £ per sq ft.  [AVG, ROUND, unit conversion]
SELECT borough,
       COUNT(*)                                AS n_lettings,
       ROUND(AVG(rent_gbp_sqm_pa) / 10.764, 2) AS avg_rent_gbp_psf  -- stored per m2, shown per sq ft
FROM deals
WHERE deal_type = 'letting'
GROUP BY borough;

-- Q4a: Average letting rent per borough, in £ per sq ft. also show the minimum and maximum rent psf. Hint: MIN and MAX [AVG, ROUND, unit conversion]
SELECT borough,
       COUNT(*)                                AS n_lettings,
       ROUND(AVG(rent_gbp_sqm_pa) / 10.764, 2) AS avg_rent_gbp_psf,  -- stored per m2, shown per sq ft
       ROUND(MIN(rent_gbp_sqm_pa) / 10.764, 2) AS min_rent_gbp_psf,
       ROUND(MAX(rent_gbp_sqm_pa) / 10.764, 2) AS max_rent_gbp_psf
FROM deals
WHERE deal_type = 'letting'
GROUP BY borough;

-- Q5: Every deal with the name of the agent whose report it came from.  [INNER JOIN]
SELECT d.deal_id, d.deal_type, d.address_text, doc.source
FROM deals AS d                    -- short aliases: d and doc
JOIN documents AS doc
  ON doc.document_id = d.document_id;   -- match each deal to its document

-- Q6: Documents that produced no deals.  [LEFT JOIN ... IS NULL]
SELECT doc.document_id, doc.source, doc.title
FROM documents AS doc
LEFT JOIN deals AS d                     -- LEFT JOIN keeps every document, even with no match
  ON d.document_id = doc.document_id
WHERE d.deal_id IS NULL;                 -- no match = the deal columns come back empty

-- Q7: Lettings with a rent above the average letting rent.  [subquery]
SELECT deal_id, address_text, ROUND(rent_gbp_sqm_pa / 10.764, 2) AS rent_gbp_psf
FROM deals
WHERE deal_type = 'letting'
  AND rent_gbp_sqm_pa > (SELECT AVG(rent_gbp_sqm_pa)      -- the inner query runs first
                         FROM deals                       -- and returns one number
                         WHERE deal_type = 'letting');

-- Q8: Same question as Q7, written with a CTE.  [WITH]
WITH avg_rent AS (                                 -- a named, temporary result you can reuse
    SELECT AVG(rent_gbp_sqm_pa) AS avg_sqm
    FROM deals
    WHERE deal_type = 'letting'
)
SELECT d.deal_id, d.address_text, ROUND(d.rent_gbp_sqm_pa / 10.764, 2) AS rent_gbp_psf
FROM deals AS d, avg_rent AS a                     -- avg_rent has one row, so this just attaches it
WHERE d.deal_type = 'letting'
  AND d.rent_gbp_sqm_pa > a.avg_sqm;

-- Q9: Rank sites by size within each borough.  [window function: RANK() OVER PARTITION BY]
SELECT borough, address, floor_area_sqm,
       RANK() OVER (PARTITION BY borough            -- restart the ranking for each borough
                    ORDER BY floor_area_sqm DESC)   -- biggest = rank 1
       AS size_rank_in_borough
FROM sites
ORDER BY borough, size_rank_in_borough;

-- Q9a: Rank sites by size within each borough. use ROW_NUMBER() instead of RANK(). Then look up what the difference is when two sites are the same size.  [window function: ROW_NUMBER() OVER PARTITION BY] 
SELECT borough, address, floor_area_sqm,
       ROW_NUMBER() OVER (PARTITION BY borough            -- restart the numbering for each borough
                          ORDER BY floor_area_sqm DESC)   -- biggest = number 1
       AS size_rank_in_borough
FROM sites
ORDER BY borough, size_rank_in_borough;

-- Q10: Each letting's rent next to its borough's average, and the gap.  [window AVG]
SELECT deal_id, borough,
       ROUND(rent_gbp_sqm_pa / 10.764, 2)                               AS rent_gbp_psf,
       ROUND(AVG(rent_gbp_sqm_pa) OVER (PARTITION BY borough) / 10.764, 2) AS borough_avg_psf,
       ROUND((rent_gbp_sqm_pa - AVG(rent_gbp_sqm_pa) OVER (PARTITION BY borough)) / 10.764, 2)
                                                                         AS gap_psf
FROM deals
WHERE deal_type = 'letting'
ORDER BY borough, deal_id;
