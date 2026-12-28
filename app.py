"""London last-mile site scorer: the dashboard.

Usage:  streamlit run app.py

Shows every scored warehouse on a map, a table of the best ones, and the real deals near a chosen warehouse.
It only reads results from the database. The scripts in src/ do the calculations.
Run it on your own computer only: the VOA list has a restricted licence, so this must not go on a public website.
"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

sys.path.append("src")                 # lets this file import from the src folder
from geo import haversine_km

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
SQM_TO_SQFT = 10.764
# Score bands: (lowest score, label, colour as red, green, blue). Darker = better.
BANDS = [
    (75, "75 or more", (14, 61, 126)),
    (60, "60 to 75", (27, 100, 190)),
    (40, "40 to 60", (51, 140, 237)),
    (0, "under 40", (132, 185, 243)),
]
DEAL_COLOUR = (235, 104, 52)


# ---------- Reading the database ----------

def connect():
    """Open the database and teach it our own distance function, so SQL can use it."""
    conn = sqlite3.connect(DB_PATH)
    conn.create_function("km_between", 4, lambda a, b, c, d: float(haversine_km(a, b, c, d)))
    return conn


@st.cache_data
def read_sites():
    """Return every scored warehouse, best first."""
    conn = connect()
    sites = pd.read_sql("""
        SELECT s.site_id, s.address, s.postcode, s.borough, ROUND(s.floor_area_sqm) AS floor_area_sqm, s.lat, s.lon,
               s.rateable_value_gbp / s.floor_area_sqm AS rv_per_sqm,
               f.pop_10km, f.km_to_centre, x.last_mile_score, x.score_rank
        FROM site_scores x
        JOIN sites s ON s.site_id = x.site_id
        JOIN site_features f ON f.site_id = x.site_id
        ORDER BY x.score_rank""", conn)
    conn.close()
    return sites


@st.cache_data
def read_deals():
    """Return every deal with its map position."""
    conn = connect()
    deals = pd.read_sql("""
        SELECT d.address_text, d.deal_type, d.deal_quarter, f.lat, f.lon
        FROM deals d
        JOIN deal_features f ON f.deal_id = d.deal_id""", conn)
    conn.close()
    return deals


def deals_near(lat, lon, radius_km):
    """Return the deals within radius_km of a point, nearest first. This is the "pull the comps" query."""
    conn = connect()
    deals = pd.read_sql("""
        SELECT ROUND(km_between(?, ?, f.lat, f.lon), 1) AS km, d.deal_type, d.address_text, d.deal_quarter,
               ROUND(d.size_sqm) AS size_sqm, d.rent_gbp_sqm_pa, d.price_gbp, d.yield_pct, doc.source
        FROM deals d
        JOIN deal_features f ON f.deal_id = d.deal_id
        JOIN documents doc ON doc.document_id = d.document_id
        WHERE km_between(?, ?, f.lat, f.lon) <= ?
        ORDER BY km""", conn, params=(lat, lon, lat, lon, radius_km))
    conn.close()
    return deals


# ---------- Filters and map ----------

def filter_sites(sites, boroughs, min_size, min_score):
    """Keep the warehouses that match the choices in the sidebar. No borough chosen means all boroughs."""
    if boroughs:
        sites = sites[sites["borough"].isin(boroughs)]
    #   Return only the sites that are big enough AND have a high enough score.
    #   Hint: the columns are "floor_area_sqm" and "last_mile_score". Compare each with >=.
    #   Hint: the shape is sites[(first check) & (second check)]. The brackets around each check are needed.
    return sites[(sites["floor_area_sqm"] >= min_size) & (sites["last_mile_score"] >= min_score)].copy()


def colour_for(score):
    """Return the colour of the score's band."""
    for lowest, _, colour in BANDS:
        #   If the score is at least `lowest`, return the colour.
        #   Hint: BANDS starts with the best band, so the first one that fits is the right one.
        #   Hint: two lines: an `if` with >=, then a `return`.
        if score >= lowest:
            return colour

def draw_map(sites, deals):
    """Draw warehouses as blue dots (darker = better score) and deals as larger orange dots."""
    points = sites[["lat", "lon"]].copy()
    points["colour"] = [colour_for(score) for score in sites["last_mile_score"]]
    points["title"] = sites["address"]
    points["detail"] = [f"Score {score:.0f}, {size:,.0f} m2"
                        for score, size in zip(sites["last_mile_score"], sites["floor_area_sqm"])]
    points = points.iloc[::-1]                    # draw the best last, so they are on top

    pins = deals[["lat", "lon"]].copy()
    pins["title"] = deals["address_text"]
    pins["detail"] = [f"Real {kind}, {quarter or 'date unknown'}"
                      for kind, quarter in zip(deals["deal_type"], deals["deal_quarter"])]

    warehouse_layer = pdk.Layer("ScatterplotLayer", points, get_position="[lon, lat]", get_fill_color="colour",
                                get_radius=60, radius_min_pixels=3, radius_max_pixels=12, pickable=True)
    deal_layer = pdk.Layer("ScatterplotLayer", pins, get_position="[lon, lat]", get_fill_color=list(DEAL_COLOUR),
                           get_radius=120, radius_min_pixels=6, radius_max_pixels=16, pickable=True,
                           stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2)
    st.pydeck_chart(pdk.Deck(
        layers=[warehouse_layer, deal_layer],
        initial_view_state=pdk.ViewState(latitude=51.50, longitude=-0.12, zoom=9.3),
        map_style="light",
        tooltip={"text": "{title}\n{detail}"},
    ), height=520)


def show_legend():
    """Explain the colours under the map."""
    entries = [(label, colour) for _, label, colour in BANDS] + [("real deal", DEAL_COLOUR)]
    dots = [f'<span style="color:rgb{colour}">&#9679;</span> {label}' for label, colour in entries]
    st.markdown("Score: " + " &nbsp; ".join(dots), unsafe_allow_html=True)


# ---------- The page ----------

def show_top_table(sites):
    """Show the best 20 warehouses that match the filters."""
    st.subheader("Best 20 warehouses")
    st.dataframe(sites.head(20), hide_index=True, width="stretch",
                 column_order=["score_rank", "last_mile_score", "address", "postcode", "borough",
                               "floor_area_sqm", "pop_10km", "km_to_centre", "rv_per_sqm"],
                 column_config={
                     "score_rank": "Rank",
                     "last_mile_score": st.column_config.NumberColumn("Score", format="%.1f"),
                     "address": st.column_config.TextColumn("Address", width="large"),
                     "postcode": "Postcode",
                     "borough": "Borough",
                     "floor_area_sqm": st.column_config.NumberColumn("Size (m²)", format="localized", step=1),
                     "pop_10km": st.column_config.NumberColumn("People within 10 km", format="localized"),
                     "km_to_centre": st.column_config.NumberColumn("Km to centre", format="%.1f"),
                     "rv_per_sqm": st.column_config.NumberColumn("VOA value (£/m²)", format="%.0f"),
                 })


def show_nearby_deals(sites):
    """Let the user pick one of the best 20 warehouses and show the real deals around it."""
    st.subheader("Real deals near a warehouse")
    top = sites.head(20).set_index("site_id")
    left, right = st.columns([3, 1])
    site_id = left.selectbox("Warehouse", top.index, format_func=lambda i: f"{top.loc[i, 'score_rank']}. {top.loc[i, 'address']}")
    radius_km = right.slider("Distance (km)", 1, 20, 10)
    site = top.loc[site_id]

    #   Call deals_near with the chosen warehouse's position and the radius, and save the result as `nearby`.
    #   Hint: site["lat"] and site["lon"] give the position. The function needs three values, in the order shown in its `def` line.
    nearby = deals_near(site["lat"], site["lon"], radius_km)
    if nearby.empty:
        st.info(f"None of our deals are within {radius_km} km. Try a longer distance. "
                "We only have 37 deals, and all the lettings are in west and north-west London.")
        return
    nearby["rent_psf"] = nearby["rent_gbp_sqm_pa"] / SQM_TO_SQFT
    nearby["price_m"] = nearby["price_gbp"] / 1_000_000
    st.dataframe(nearby, hide_index=True, width="stretch",
                 column_order=["km", "deal_type", "address_text", "deal_quarter", "size_sqm",
                               "rent_psf", "price_m", "yield_pct", "source"],
                 column_config={
                     "km": st.column_config.NumberColumn("Km away", format="%.1f"),
                     "deal_type": "Type",
                     "address_text": st.column_config.TextColumn("Address", width="large"),
                     "deal_quarter": "When",
                     "size_sqm": st.column_config.NumberColumn("Size (m²)", format="localized", step=1),
                     "rent_psf": st.column_config.NumberColumn("Rent (£/sq ft a year)", format="%.2f"),
                     "price_m": st.column_config.NumberColumn("Price (£m)", format="%.2f"),
                     "yield_pct": st.column_config.NumberColumn("Yield (%)", format="%.2f"),
                     "source": "Source",
                 })
    st.caption("Most of these deals are from 2017. Rents have risen since then, so check the date before you compare.")


def show_method():
    """Explain the score and its limits in plain words."""
    with st.expander("How the score works, and what it can't tell you"):
        st.markdown("""
- **Score (0 to 100):** people within 10 km (60%), price of the area, where cheaper is better (25%), and size (15%).
  The weights are a judgement, not something the data proved.
- **What the regression found:** 100,000 more people within 10 km goes with a 1.3% higher rent estimate per m².
  Location, size and building type together explain about 17% of the differences between warehouses.
- **VOA value:** the government's estimate of a year's rent. Use it to compare places, not as today's rent.
- **Not included:** road access, loading doors, building condition, and whether a site is available.
- Distances are straight lines, not driving routes.""")


def main():
    st.set_page_config(page_title="London last-mile site scorer", layout="wide")
    st.title("London last-mile site scorer")
    st.write("Which London warehouses are best placed for deliveries to homes, and what have places nearby rented or sold for?")
    sites, deals = read_sites(), read_deals()

    st.sidebar.header("Filters")
    boroughs = st.sidebar.multiselect("Boroughs", sorted(sites["borough"].unique()), placeholder="All boroughs")
    min_size = st.sidebar.slider("Smallest size (m²)", 200, 10_000, 200, step=100)
    min_score = st.sidebar.slider("Lowest score", 0, 100, 0)
    chosen = filter_sites(sites, boroughs, min_size, min_score)
    st.sidebar.metric(f"Warehouses shown (of {len(sites):,})", f"{len(chosen):,}")

    if chosen.empty:
        st.warning("No warehouses match these filters. Lower the size or the score.")
        return
    draw_map(chosen, deals)
    show_legend()
    show_top_table(chosen)
    show_nearby_deals(chosen)
    show_method()
    st.caption("Warehouses: VOA 2026 rating list, restricted licence. Contains OS data © Crown copyright and database right 2026. "
               "Contains Royal Mail data © Royal Mail copyright and database right 2026. "
               "Contains National Statistics data © Crown copyright and database right 2026.")


if __name__ == "__main__":
    main()
