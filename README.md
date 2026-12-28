# London last-mile site scorer

**Which London warehouses are best placed for deliveries to homes, and what have places nearby rented or sold for?**

This project scores 13,518 London warehouses from 0 to 100, using government data. It also reads real property deals out of agents' PDFs with an LLM (Claude), and shows both on a map.

```
VOA warehouse list -> clean -> find positions --+
Census 2021 population -> people nearby --------+--> SQLite --> regression, score --> Streamlit map
Agents' PDFs -> text -> Claude -> checks -------+
```

## Main results

- **Location matters, but it doesn't explain much.** 100,000 more people within 10 km goes with a 1.3% higher rent estimate per m² (95% range 1.1% to 1.5%). Size and building type explain 11.6% of the differences between warehouses. Adding people nearby brings that to 16.6%.
- **The best sites are mostly in inner London, not the centre.** Waltham Forest, Greenwich, Southwark and Newham have the most warehouses in the top 10%.
- **The LLM found all 28 deals in the test set, with no extras** and every scored field right. This is a small test on clean tables, so it doesn't prove the method always works.
- **Government rent estimates are far below today's rents.** Four lettings from 2024 were about 2.5 times the estimate for their area. I use the estimates to compare places, never as today's rent.

## How it works

| Step | What happens | Script |
|---|---|---|
| Warehouses | Keeps 14,000 industrial buildings of 200 m² or more from the VOA list of business properties | `load_sites.py` |
| Positions | Turns postcodes into latitude and longitude (99.3% found) | `geocode_sites.py` |
| Data checks | Lists suspicious rows for a person to look at | `checks.py` |
| Population | Loads the residents of 273,565 postcodes in and around London | `load_population.py` |
| Location | Counts people within 5, 10 and 20 km, and measures the distance to Charing Cross | `site_features.py` |
| Deals | Turns PDFs into text, asks Claude for the deals, then checks each one against rules and its quote | `extract_text.py`, `extract_deals.py` |
| Accuracy | Compares Claude's deals with a labelled test set | `evaluate.py` |
| Loading | Merges duplicates, converts units and saves 37 deals (25 lettings, 12 sales) | `load_deals.py`, `locate_deals.py` |
| Regression | Tests whether better locations have higher rent estimates | `regression.py` |
| Score | People nearby 60%, price of the area 25%, size 15% | `score_sites.py` |

[DECISIONS.md](DECISIONS.md) explains why I made each choice.

## Limits

- The score weights are a judgement, not something the data proved. If I only count people nearby, none of the current top 100 stays in the top 100.
- Rent estimates are the VOA's rateable values, not rents that someone agreed to pay.
- There are only 37 deals. All 25 lettings are in west and north-west London, and 21 of them are from 2017.
- The test set was labelled by Claude, not by hand, and the extractor is also Claude, so both could make the same mistake.
- Distances are straight lines. They ignore roads, traffic and the Thames.
- The score knows nothing about road access, loading doors, building condition or whether a site is available.

## How to run it

You need Python 3.14 and [Claude Code](https://code.claude.com/docs) (only for reading new PDFs). The commands are for Windows.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Then download the data. It is not in this repo, because it is large or licensed.

| Data | Where to get it | Where to put it |
|---|---|---|
| VOA 2026 list, summary valuations (baseline CSV) | [VOA rating list downloads](https://voaratinglists.blob.core.windows.net/html/rlidata.htm). Read the licence first: it is restricted | `data/raw/voa/` |
| Census 2021 residents per postcode, `pcd_p001.csv` | [Nomis](https://www.nomisweb.co.uk/sources/census_2021_pc) | `data/raw/census/` |
| Postcode positions, unzipped to `codepo_gb` | [OS Code-Point Open](https://osdatahub.os.uk/downloads/open/CodePointOpen) | `data/raw/census/` |
| The five PDFs | Links and file names are in `DOCUMENTS` in `src/load_deals.py` | `data/raw/docs/` |
| Postcode of each deal, `deal_locations.csv` | Made for this project from the VOA list, so I can't share it here. Columns: `address\|postcode\|precision\|note` | `data/clean/` |

Run everything, then open the map:

```
python src/pipeline.py
streamlit run app.py
```

Run the tests:

```
python -m pytest
```

The map must stay on your own computer, because it shows data from the VOA list.

## How it was built

I built this with Claude as a coding partner. Claude wrote most of the code and explained it line by line. I filled in parts of the scripts, ran everything, checked the results and made the final choices.

## Data sources

- Valuation Office Agency (VOA) 2026 rating list. It is not open data: its [terms](https://www.tax.service.gov.uk/view-my-valuation/terms-and-conditions) limit use to business rates purposes. No VOA records are in this repo.
- Contains OS data © Crown copyright and database right 2026. Contains Royal Mail data © Royal Mail copyright and database right 2026. Contains National Statistics data © Crown copyright and database right 2026.
- Postcode lookups by [postcodes.io](https://postcodes.io).
- Deals from documents published by Savills, CBRE, Clay Street, Glenny and EG News.
