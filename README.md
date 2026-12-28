# London last-mile site scorer

**Which London warehouses are best placed for deliveries to homes, and what have places nearby rented or sold for?**

**[Open the map](https://itsaram-ai.github.io/last-mile-scorer/)**

[![The map, with a ranked list of buildings next to it](docs/preview.png)](https://itsaram-ai.github.io/last-mile-scorer/)

The map scores 9,279 London warehouses and industrial buildings from 0 to 100, using only open data. It also shows 37 real property deals, which an LLM (Claude) read out of agents' PDFs.

You can use it to:

- **Find a site.** Choose how far your deliveries go, how much space you need and what matters more, and get a ranked list to download.
- **Check a place.** Type a London postcode or click the map to see how many people live around it, and what was let or sold nearby.
- **Compare boroughs** by people nearby, number of buildings or the ground they cover.
- **Save buildings** and compare them side by side.

It can't tell you if a building is available or what it costs today.

## Two versions

| | Public version | Private version |
|---|---|---|
| Warehouses from | OpenStreetMap, through Overture Maps (open data) | Valuation Office Agency (VOA) list (not open data) |
| Score | People nearby 80%, size 20%, and you can change the balance | People nearby 60%, price of the area 25%, size 15% |
| Database | `data/open.db` | `data/scorer.db` |
| Map | Web page in `docs/`, for everyone | `app.py`, only on my own computer |

The VOA list may only be used for business rates purposes, so it stays on my computer. The public version never opens it, and tests check this. Both versions share the same code for distances, population and scoring.

## The public version

```
OpenStreetMap buildings -> warehouses and industrial buildings --+
Census 2021 + postcode positions -> people nearby ---------------+--> data/open.db --> score --> docs/ --> web page
Deals read by Claude from PDFs -> open_data/deals.csv -----------+
```

- **The best places are in inner London.** Southwark, Tower Hamlets, Islington and Waltham Forest have the most buildings in the top 10%.
- **Real delivery sites come out near the top:** a DPD depot, the Bricklayers Arms Distribution Centre and a Royal Mail delivery office are all in the top 15. That is a good sign, but not proof that the score works.

What to keep in mind:

- There is no price in the public score, so central areas do well even though they are expensive.
- OpenStreetMap is made by volunteers, so some warehouses are missing. 5,792 of the buildings are only known to stand on industrial land, and may not be warehouses.
- Size is the ground a building covers. It misses upper floors, and one building can hold several units.
- The deal dots mark the road or estate, not the exact unit. Most deals are from 2017.

### Build it yourself

You need Python 3.12 or newer. The commands are for Windows.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Download two open files into `data/raw/census/`: residents per postcode, `pcd_p001.csv`, from [Nomis](https://www.nomisweb.co.uk/sources/census_2021_pc), and [OS Code-Point Open](https://osdatahub.os.uk/downloads/open/CodePointOpen), unzipped to `codepo_gb`. The buildings download by themselves. Overture removes old releases after a while, so if the download fails, put a newer one in `RELEASE` in `src/open_sites.py`.

```
python src/open_sites.py
python src/open_map.py
python src/open_basemap.py
python -m http.server 8000 --directory docs
```

Then open http://localhost:8000.

## The private version

This one scores 13,518 warehouses from the VOA list, and adds a price for each area. The code is here, but the VOA data and the map are not.

```
VOA warehouse list -> clean -> find positions --+
Census 2021 population -> people nearby --------+--> SQLite --> regression, score --> Streamlit map
Agents' PDFs -> text -> Claude -> checks -------+
```

### Main results

- **Location matters, but it doesn't explain much.** 100,000 more people within 10 km goes with a 1.3% higher rent estimate per m² (95% range 1.1% to 1.5%). Size and building type explain 11.6% of the differences between warehouses. Adding people nearby brings that to 16.6%.
- **The best sites are mostly in inner London, not the centre.** Waltham Forest, Greenwich, Southwark and Newham have the most warehouses in the top 10%.
- **The LLM found all 28 deals in the test set, with no extras** and every scored field right. This is a small test on clean tables, so it doesn't prove the method always works.
- **Government rent estimates are far below today's rents.** Four lettings from 2024 were about 2.5 times the estimate for their area. I use the estimates to compare places, never as today's rent.

### How it works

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

### Limits

- The score weights are a judgement, not something the data proved. If I only count people nearby, none of the current top 100 stays in the top 100.
- Rent estimates are the VOA's rateable values, not rents that someone agreed to pay.
- There are only 37 deals. All 25 lettings are in west and north-west London, and 21 of them are from 2017.
- The test set was labelled by Claude, not by hand, and the extractor is also Claude, so both could make the same mistake.
- Distances are straight lines. They ignore roads, traffic and the Thames.
- The score knows nothing about road access, loading doors, building condition or whether a site is available.

### How to run it

You need Python 3.14, the packages from above, and [Claude Code](https://code.claude.com/docs) (only for reading new PDFs).

Download the data. It is not in this repo, because it is large or licensed.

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

Run the tests of both versions:

```
python -m pytest
```

The map must stay on your own computer, because it shows data from the VOA list.

## How it was built

I built this with Claude as a coding partner. Claude wrote most of the code and explained it line by line. I filled in parts of the scripts, ran everything, checked the results and made the final choices.

## Licence

The code is open source under the [MIT licence](LICENSE). The data files have their own licences, listed in [open_data/README.md](open_data/README.md).

## Data sources

- Buildings and place names: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [Overture Maps Foundation](https://overturemaps.org), under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
- Private version only: Valuation Office Agency (VOA) 2026 rating list. It is not open data: its [terms](https://www.tax.service.gov.uk/view-my-valuation/terms-and-conditions) limit use to business rates purposes. No VOA records are in this repo.
- Contains OS data © Crown copyright and database right 2026. Contains Royal Mail data © Royal Mail copyright and database right 2026. Contains National Statistics data © Crown copyright and database right 2026.
- Postcode lookups by [postcodes.io](https://postcodes.io).
- Deals from documents published by Savills, CBRE, Clay Street, Glenny and EG News.
