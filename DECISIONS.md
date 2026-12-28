# Decisions

## M0: Setup

**Why a virtual environment?** It has its own Python and its own installed libraries, so two projects can use different pandas versions without clashing, and deleting it can't break my system Python.

**Why raw data stays out of git:** raw data is big and can be downloaded again, and git is for code, not data. Some sources are also licensed (the VOA list is under a restricted licence), so they must not be shared publicly.

## M1: Database

**SQLite** because it's real SQL in one file with nothing to install. The SQL transfers to Postgres or a cloud warehouse later.

**Three tables:** `sites` (VOA warehouses), `documents` (agent reports and articles), `deals` (lettings and sales found in documents).
- `deals.document_id` is required: every deal must come from a source I can point to.
- `deals.site_id` can be empty: many deals mention places I can't match to a VOA property, and I still want them.
- `deals.source_quote` stores the sentence each deal came from, so any number can be checked by eye.

**Units:** all areas in m² and rents in £ per m² per year. London agents quote £ per sq ft, so I convert on the way in (1 m² = 10.764 sq ft) and show psf only in outputs. One unit per column avoids mixed-unit bugs.

**Constraints** (CHECK, UNIQUE, foreign keys, STRICT tables) reject bad data at the door, e.g. a 40% yield or a letting with no rent. I tested six deliberate bad inserts and all were rejected. Lesson: a CHECK passes when the value is NULL, so the date check uses `IS` rather than `=`.

## M2: Loading London warehouses

**Source:** VOA 2026 summary valuations file (baseline, epoch 0005). Chosen over the list entries file because it includes floor area. The file is `*`-separated, has no header and mixes record types; I read only the `01` (property summary) lines, one line at a time.

**Licence:** the VOA list is not open data. Its terms limit use to business rates purposes, and it can only be passed on for the same uses. So no VOA records go in git. Open question: ask the VOA whether a non-commercial project like this one, and publishing its summary results, is allowed.

**Filters** (1,991,470 records → 14,000 sites):
- London only: the 33 council codes 5030–5990 → 300,165
- Industrial descriptions: warehouse, workshop, factory, distribution, store, storage depot
- Excluded retail warehouses, superstores and vehicle repair workshops. They matched my keywords by accident ("SUPERSTORE AND PREMISES" contains "STORE AND PREMISES") but aren't logistics.
- Area in m² (GIA/GEA/NIA) and at least 200 m², because smaller units are too small for last-mile use
- 321 duplicate UARNs dropped (kept the first). Known limitation.

**Loading** uses an upsert on `voa_ref`, so rerunning never creates duplicates. Changing a filter needs a rebuild, because an upsert never deletes rows.

**Geocoding** with postcodes.io: distinct postcodes only (4,246 for 14,000 sites), bulk requests of 100, every answer cached in `data/cache/postcodes.json` so a rerun costs nothing, and retries with back-off.
- First pass: 95.5% of sites got coordinates. 321 postcodes weren't recognised because they've been retired since VOA recorded them (e.g. BR2 9PZ, retired January 2025).
- Second pass: looked those up in postcodes.io's retired-postcodes data, which keeps their old location → 13,903 sites. After blanking one site with a Norfolk postcode, the final figure is **13,902 of 14,000 (99.3%)**.
- 41 postcodes (97 sites) can't be located. Most end in "ZZ", which councils use as placeholders for properties with no real postcode. Accepted as a known gap.
- The cache stores three states per postcode: found, not yet checked, and checked but unknown. That way nothing is ever asked twice.

**Data checks** (`src/checks.py`) flag values that are possible but suspicious, as opposed to the CHECK constraints, which block impossible ones. Results on 14,000 sites:
- 1 site had a postcode outside London (a Barking property with a Norfolk postcode, a VOA data error). The geocoder now blanks out any coordinates outside a box around Greater London, so the fix is reapplied on every rebuild.
- 14 sites (0.1%) have rateable value per m² below £10 or above £500, mostly part-floor units. Kept, but treated as outliers.
- 26 sites (0.2%) share an address and size with another record. Kept; a known limitation.
- Median rateable value is £131/m² (about £12 psf). That's below current market rents, because rateable values are set at a fixed past valuation date.

## M3: Extracting deals

**Documents:** 5 public PDFs that name individual London deals: two sales brochures, a CBRE appraisal, an agent databook and a news article. Most quarterly market reports only give averages, so I used documents with comparable-deal tables instead.
- Known limitation: most rents are from 2017, with a few from 2024, so any rent analysis must account for the deal's year.
- Only completed deals count. Asking rents and "under offer" deals are excluded.
- The PDFs belong to their publishers, so they stay in `data/raw/` and out of git.

**Extraction:** Claude (Sonnet, through Claude Code) reads the useful pages and returns a list of deals. Python then checks every deal.
- Claude copies numbers as written, in sq ft. Python does the unit conversions, because language models can make arithmetic mistakes.
- A pydantic model refuses deals that break the rules, e.g. a letting with no rent or a yield above 15%.
- Each deal needs a quote that really appears in the document. This catches invented deals, but not wrong numbers, so accuracy is measured separately.
- If a document's own sq ft and sq m disagree by more than 5%, the deal is kept but flagged for a person to check.
- Claude gets no tools, so hidden instructions in a document can't make it do anything.

**Accuracy test:** a gold set of 28 correct deals from 4 pages (`data/gold/gold_deals.csv`), fixed before the extraction was run on those documents. `evaluate.py` compares the two.
- Known limitation: the gold set was labelled by an AI (Claude) from the PDF pages, not by a person. The extractor is also Claude, so both could make the same mistake.
- Greater London only, so Watford, Poyle and similar places are left out.
- Sales of land or development sites are left out, including VDC Distribution Centre in Wembley, which CBRE lists under "Land Values".
- Numbers are copied as the document gives them, even when they look wrong (455 Sunleigh Road).

**Result:** Claude found all 28 gold deals with no extras, and every scored field was right (status, size, rent, price, yield, month).
- 28 deals is a small test, mostly clean tables in one CBRE report. It shows the method works on documents like these, not that it is always right.
- Two Glenny lettings were refused because the document gives no rent.

**Loading:** 38 completed deals became 37 (25 lettings, 12 sales) after merging one duplicate.
- Trafalgar Trading Estate is in two documents, at £27.4m and £27.45m. Two records are merged if the addresses are similar and size, rent and price are within 2%. The first is kept and its empty fields are filled from the second.
- Different months mean different deals. Unit 2 Origin was let in Nov 2017 at £15.00 per sq ft and again in June 2024 at £32.25, so both are kept.
- For sales, the rent current tenants pay is not stored, because it isn't a new market rent.
- 455 Sunleigh Road is stored with no size, because the document's two sizes disagree and I can't tell which is right.
- To check: CBRE gives Unit 2 Origin and Unit 2 Metropolitan Park the same size (36,015 sq ft) and month. One may be a copying error in the report. Both are kept.
- Two Glenny sales have no month, so they can't be used in anything that depends on the date.

## M4: Location

**Population:** Census 2021 residents per postcode (Nomis table P001), placed on the map with OS Code-Point Open.
- I first planned to use LSOA areas (about 1,500 people each), but ONS now asks for a login to download their centre points. Postcodes are free and more precise.
- The census uses 2021 postcodes and the map file uses today's, so a very small share of people (under 0.1%) has no position and is left out.
- Postcodes up to about 20 km outside London are kept, because a warehouse on the edge also serves people outside London.
- Contains OS data © Crown copyright and database right 2026. Contains Royal Mail data © Royal Mail copyright and database right 2026. Contains National Statistics data © Crown copyright and database right 2026.

**Location features:** residents within 5, 10 and 20 km of each warehouse, plus the distance to Charing Cross.
- Distances are straight lines (haversine formula). They ignore roads, traffic and the Thames, so they overstate how many people a van can really reach.
- Warehouses that share a postcode share the same position, so each of the 4,178 different locations is only calculated once.
- Check: the City and inner boroughs have the most people within 10 km, and Havering, Bexley and Hillingdon are near the bottom, as expected.
- Population alone favours central London, where space is small and expensive. The score in M5 has to balance that.

**Where the deals are:** a table (`data/clean/deal_locations.csv`) gives each of the 37 deals a postcode, and `src/locate_deals.py` gives it the same location features as the warehouses.
- The documents mostly give a street or estate name, so Claude looked each one up in the VOA list and checked some of them online. I have not checked them all myself.
- Each position is marked as unit (that unit is in the VOA list), estate (right estate, unit not confirmed) or street (only the street is known).
- The file stays out of git, because the postcodes come from the VOA list and its licence is restricted.
- `deals.site_id` stays empty. A postcode is enough for location, and linking a deal to the wrong building would be worse than no link.
- Limitation: all 25 lettings are in west and north-west London, so they can't show how rents change across the whole city.

**Drive times:** postponed. They need an account with a routing service, and straight-line distance is enough for a first version. I'll add them later and check whether the ranking changes.

## M5: Score and regression

**The question:** do warehouses in better locations cost more to rent?

**Which rents to use:** the regression uses the VOA's rateable value per m² for about 13,900 warehouses, not my 25 real lettings.
- My lettings are all in four postcode districts in west and north-west London, and 21 of the 25 are from 2017. They can't show how rent changes between good and bad locations.
- Rateable value is the government's estimate of a year's rent, used for business tax. It covers all of London, and every building is valued at the same date.
- Known limitation: it is an estimate, not a rent someone agreed to pay. A result here shows what the VOA thinks location is worth, which may differ from the market.
- The 25 real lettings are kept as a check: each one is compared with the typical VOA value nearby.

**How the regression is set up:**
- Only one location column is used at a time. People within 5, 10 and 20 km and distance to the centre almost move together (correlation 0.94 to 0.99, ignoring the sign), so in one model their effects can't be separated.
- Size and building type are included, because large buildings and workshops have lower values per m² for reasons that aren't location.
- Values are put on a log scale, so results read as percentages and a few very high values don't dominate.
- Warehouses below £10 or above £500 per m² are left out as outliers (the same limits as the M2 checks).
- Warehouses in one postcode are treated as a group when working out how certain the results are, because they share a position and are often valued together.

**Regression results** (13,888 warehouses in 4,198 postcodes, with size and building type held the same):
- 100,000 more people within 10 km goes with a 1.3% higher rent estimate per m² (95% range 1.1% to 1.5%). Each extra km from the centre goes with 1.8% less (1.5% to 2.0%).
- So location matters, but it doesn't explain much. Size and type alone explain 11.6% of the differences, and adding people nearby brings that to 16.6%. Things I don't measure, such as age, condition and road access, probably matter a lot.
- This shows that the two go together, not that more people cause higher rents.
- Check against real lettings: the 2017 rents are close to the VOA values nearby (median 1.06 times), but the four 2024 rents are about 2.5 times higher. So I use rateable value to compare places, never as today's rent.

**The score** (`src/score_sites.py`): 0 to 100 for each warehouse, made of three parts.
- People within 10 km, 60%: reaching many homes quickly is the point of last-mile.
- Price of the area, 25%: cheaper areas score higher. This balances the people part, which would otherwise only pick central London.
- Size, 15%: from 0 at 200 m² to 1 at 5,000 m², because very small units can't handle many parcels.
- The weights are my judgement, not something the data proved. The script tries other weights to show how much the top 100 changes.
- People and price are turned into positions in the list (percentiles), so a few extreme values can't dominate.
- The price is the median within 1 km, not the building's own value. My first version used the building's own value, and wartime deep shelters came out near the top: they are cheap because vans can't use them.
- Sites in basements, underground or on upper floors are left out (370 sites), found by words in the address. Some that don't say so will be missed.
- The score doesn't know about road access, loading doors, building condition or whether a site is available. It is a shortlist to check, not a buying decision.

## M6: Dashboard

**What it is:** a Streamlit page (`app.py`) with a map of the scored warehouses, a table of the best 20, and the real deals near a chosen warehouse. Filters: borough, size and score.
- The page only reads results from the database. The scripts do the calculations, so the page is quick and always shows the saved numbers.
- The nearby-deals search is one SQL query. SQLite has no distance function, so the page gives it mine from `src/geo.py`, and SQL can then use it like a built-in one.
- Darker blue means a better score, in four fixed bands. The bands don't change when the filters change, so a colour always means the same thing.
- If no deals are close, the page says so instead of showing an empty table. With only 37 deals this happens often, especially in south and east London.
- Limits are shown on the page: the weights are a judgement, most deals are from 2017, and VOA values aren't today's rents.

**It stays on my computer.** The VOA list has a restricted licence, so I don't publish the page, and any screenshot I share must not show the warehouse table or addresses.

## M7: Pipeline and tests

**One command:** `python src/pipeline.py` runs all 12 scripts in order and stops at the first one that fails, so later steps never use half-finished data.
- It first checks that the downloaded files are there, so a missing file is reported straight away instead of halfway through.
- `--rebuild` renames the old database as a backup and builds a new one. This shows that the results come from the raw files and the code, not from something I changed by hand.
- Slow or costly steps reuse their old results: postcode lookups come from the cache, and documents Claude has already read are not sent again.
- One input can't be rebuilt from a download: the postcode of each deal, which was looked up once and saved in a file.

**Tests:** 20 small checks with pytest, on the parts where a mistake would be easy to miss: distance, address cleaning, unit conversion, duplicate deals, the database rules, and the direction of the score (more people nearby must score higher, a more expensive area lower).
- They use made-up data, so they run in seconds and need no downloads.
- They check that the code does what I meant. They don't check that the score is a good idea.

## M8: Public version with open data

**The problem:** I want this project to be open source, with a map anyone can open. But the VOA list may only be used for business rates purposes, so I can't publish it or a map made from it.

**The choice:** keep the private version as it is, and add a second version next to it that uses only open data. I didn't want to delete anything, or wait for permission.
- The two versions have separate databases: `data/scorer.db` (private) and `data/open.db` (open). The public scripts never open the private one.
- Tests check this: the published files may only have the columns I expect, the public scripts may not mention the private files, and no database or raw data may be in git.
- Distances, population and scoring use the same functions in both versions, so they can't drift apart.

**Warehouses:** OpenStreetMap buildings, downloaded through Overture Maps because it is free, needs no account and has the whole of London in one place. The licence (ODbL) allows publishing if I credit OpenStreetMap and share the data under the same licence.
- I keep buildings of 200 m² or more that are mapped as a warehouse or industrial (3,487), plus buildings of no stated type that stand on industrial land (5,792). Without the second group, most industrial estates would be nearly empty. The map says which is which.
- 346 buildings are left out because of their name: sewage works, substations, bus garages, data centres and similar. Others without a clear name will be missed.
- Many buildings have no name, so they are called after the nearest road.
- Postcodes are the nearest one, so they can differ from the postal address.

**Score:** people within 10 km 80%, size 20%. There is no open price for each building, so I left price out and kept the balance between the other two (60 to 15 is the same as 80 to 20).
- This means that central areas score higher here than in the private version, because nothing balances them for being expensive.
- Size is the ground the building covers, not its floor area.

**Deals:** the 37 deals are facts from five published documents, and each one links to its source. Their positions had to be found again, because the private ones came from the VOA list. Now each deal is placed at its road or estate in OpenStreetMap. The names are in `open_data/deals.csv`, matched by Claude.

**A plain web page instead of Streamlit:** nothing needs calculating while someone uses the map, so two data files and one page are enough. GitHub Pages hosts it for free, it opens quickly and it never goes to sleep, which free Streamlit apps do. `app.py` stays as the private map.

**Licence:** MIT for the code, so anyone can use it. The data keeps its own licences.

**Not settled:** this file and the README still include summary results from the VOA list, such as averages. They contain no VOA records, but the terms don't say clearly if summaries are allowed.

## M9: Making the public map useful

**Who it is for:** the first version showed a score but didn't help anyone decide something. I rebuilt it around four jobs: finding a site for a van depot or a small bike base, checking an address, comparing boroughs, and comparing a few saved buildings.

**The user sets the score:** a bike courier and a van fleet need different places, so people can choose 5, 10 or 20 km and change the balance between people and size. It starts at 10 km and 80/20, which gives the same scores as `src/open_map.py`. The page now calculates the score itself, because the settings can change.

**Checking any place:** the page can't load 273,565 postcodes, so I added up the residents in squares of about 500 m. Around the buildings I tested, this was within 0.3% of the exact count for 10 km in a typical case, and 1.2% at worst. Within 5 km the worst case was 3.3%.

**Distance to a main road:** measured in a straight line to the nearest motorway or trunk road, such as the A40. It is a filter and not part of the score, because I have no evidence for how much it should count.

**The background map:** the page draws its own quiet map of boroughs, water and main roads, so the dots stand out, and shows OpenStreetMap's street map close up. Overture's borough outlines were too rough, so mine come from the postcodes: each spot belongs to the borough of its nearest postcode. They are close to the real borders but not exact.

**The look:** based on British road signs, with green for main routes and yellow for the numbers that matter. The font is Overpass, which comes from American road signs and is free to use.

**Outside services:** a typed postcode goes to postcodes.io to find its position. Saved buildings stay in the visitor's own browser.
