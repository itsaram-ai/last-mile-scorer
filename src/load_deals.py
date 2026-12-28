"""Load Claude's accepted deals into the `documents` and `deals` tables.

Usage:  python src/load_deals.py

What it does:
  1. Reads the accepted deals from data/clean/deals/ and keeps only the completed ones.
  2. Merges deals that appear in more than one document.
  3. Converts sq ft to sq m, using the Deal class, and saves everything in data/scorer.db.
It empties both tables first, so you can run it again without creating duplicates.
"""
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

from models import Deal

# ---------- Settings ----------

DEALS_DIR = Path("data/clean/deals")
DB_PATH = Path("data/scorer.db")

# One entry per document: publisher, title, type, date published and web link.
# Clay Street and Glenny don't give an exact publication date, so theirs is the date the PDF was made.
DOCUMENTS = {
    "savills_adams_bridge_2025": (
        "Savills", "Industrial Land at Adams Bridge Works, Wembley", "brochure", "2025-10-23",
        "https://assets.savills.com/properties/GB0977S334322/6c6379d74f932d2f3ea51ad66d253ad0-adams-bridge-works-south-way-wembley-brochure-oct-2025.pdf"),
    "cbre_abbey_road_2018": (
        "CBRE", "Development Options Appraisal Report, Land at Abbey Road", "appraisal", "2018-03-22",
        "https://www.london.gov.uk/sites/default/files/54.pdf"),
    "claystreet_abbeymead_2025": (
        "Clay Street", "Abbeymead Industrial Park, Waltham Abbey", "brochure", "2025-05-21",
        "https://www.claystreet.co.uk/wp-content/uploads/2025/06/Abbeymead-Industrial-Park-Waltham-Abbey.pdf"),
    "glenny_databook_2025q3": (
        "Glenny", "Databook Q3 2025", "market_report", "2025-11-11",
        "https://www.glenny.co.uk/dam/jcr:69a31e94-6b11-4f0b-a513-022a7169086b/databookpdf-q3-2025-full.pdf"),
    "egnews_trafalgar_2024": (
        "EG News", "Delancey completes £27m north London industrial estate sale", "news", "2024-10-07",
        "https://delancey.com/wp-content/uploads/2024/10/Delancey-completes-27m-north-London-industrial-estate-sale-_-EG-News.pdf"),
}

# Two records are the same deal if their addresses share this part of their words...
MIN_SHARED_WORDS = 0.6
# ...and their size, rent and price differ by no more than 2%.
MAX_DIFFERENCE = 0.02


# ---------- Find and merge duplicates ----------

def words(address):
    """'Unit 2, Origin' -> {'unit', '2', 'origin'}"""
    return set(re.findall(r"[a-z0-9]+", address.lower()))


def is_close(a, b):
    """True if two numbers are within 2% of each other, or if one of them is missing."""
    if a is None or b is None:
        return True
    # (1 line): return True if the difference, as a share of the bigger number, is at most MAX_DIFFERENCE.
    return abs(a - b) / max(a, b) <= MAX_DIFFERENCE


def is_same_deal(a, b):
    """True if two records describe the same letting or sale."""
    if a.deal_type != b.deal_type:
        return False
    if a.deal_month and b.deal_month and a.deal_month != b.deal_month:
        return False                               # the same unit can be let again years later: a new deal
    words_a, words_b = words(a.address_text), words(b.address_text)
    shared = len(words_a & words_b) / min(len(words_a), len(words_b))
    if shared < MIN_SHARED_WORDS:
        return False
    return (is_close(a.size_sqft, b.size_sqft) and is_close(a.rent_psf, b.rent_psf)
            and is_close(a.price_gbp, b.price_gbp))


def merge(main, other):
    """Keep `main`, and fill its empty fields from `other`."""
    filled = {field: value for field, value in other.model_dump().items() if getattr(main, field) is None}
    return main.model_copy(update=filled)


def remove_duplicates(records):
    """Turn a list of (document, deal) pairs into a list where each deal appears once."""
    unique = []
    for document, deal in records:
        for i, (kept_document, kept) in enumerate(unique):
            if document != kept_document and is_same_deal(kept, deal):
                unique[i] = (kept_document, merge(kept, deal))
                print(f"  merged: {deal.address_text} ({document}) into {kept_document}")
                break
        else:                                      # no duplicate found
            unique.append((document, deal))
    return unique


# ---------- Read and save ----------

def read_completed_deals():
    """Return (document, deal) pairs for every completed deal in every document."""
    records = []
    for document in DOCUMENTS:
        result = json.loads((DEALS_DIR / f"{document}.json").read_text(encoding="utf-8"))
        deals = [Deal(**item) for item in result["accepted"]]
        # (1 line): make a list called `completed` with only the deals whose status is "completed".
        completed = [deal for deal in deals if deal.status == "completed"]
        print(f"  {document:<28} {len(completed):>3} completed of {len(deals)}")
        records += [(document, deal) for deal in completed]
    return records


def to_row(document_id, deal):
    """Turn a Deal into the values for one row of the `deals` table."""
    # (1 line): set `rent` to the deal's rent per sq m for a letting, and to None for a sale.
    rent = deal.rent_gbp_sqm_pa if deal.deal_type == "letting" else None
    size = None if deal.size_warning else deal.size_sqm      # we can't tell which size is right, so store neither
    return (document_id, deal.deal_type, deal.address_text, deal.borough, size, rent, deal.price_gbp,
            deal.yield_pct, deal.tenant, deal.buyer, deal.deal_quarter, deal.source_quote)


def save(records):
    """Replace the contents of `documents` and `deals`. If anything fails, nothing changes."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    with conn:                                     # one transaction: all of it is saved, or none of it
        conn.execute("DELETE FROM deals")
        conn.execute("DELETE FROM documents")
        ids = {}
        for document, (source, title, doc_type, published, url) in DOCUMENTS.items():
            cursor = conn.execute(
                """INSERT INTO documents (source, title, doc_type, url, file_path, published_date, extracted_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (source, title, doc_type, url, f"data/raw/docs/{document}.pdf", published,
                 date.fromtimestamp((DEALS_DIR / f"{document}.json").stat().st_mtime).isoformat()))
            ids[document] = cursor.lastrowid
        conn.executemany(
            """INSERT INTO deals (document_id, deal_type, address_text, borough, size_sqm, rent_gbp_sqm_pa,
                                  price_gbp, yield_pct, tenant, buyer, deal_quarter, source_quote)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [to_row(ids[document], deal) for document, deal in records])
    counts = conn.execute("SELECT deal_type, COUNT(*) FROM deals GROUP BY deal_type").fetchall()
    conn.close()
    return counts


def main():
    print("Reading deals")
    records = read_completed_deals()

    print("\nLooking for duplicates")
    unique = remove_duplicates(records)
    print(f"  {len(records)} deals in, {len(unique)} left")

    print("\nSaved in the database")
    for deal_type, n in save(unique):
        print(f"  {deal_type:<8} {n}")


if __name__ == "__main__":
    main()
