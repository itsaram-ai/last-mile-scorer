"""Score Claude's deals against the gold set (the correct answers).

Usage:  python src/evaluate.py

Only the pages listed in data/gold/gold_deals.csv are scored. It answers three questions:
  1. Recall: of the real deals, how many did Claude find?
  2. Precision: of the deals Claude gave us, how many are real?
  3. Accuracy: for the deals it found, how often is each field right?
Then it prints every mistake, so you can look it up in the PDF.
"""
import csv
import json
import re
from pathlib import Path

# ---------- Settings ----------

GOLD_CSV = Path("data/gold/gold_deals.csv")
DEALS_DIR = Path("data/clean/deals")

# Which fields matter for each type of deal.
FIELDS = {
    "letting": ["status", "size_sqft", "rent_psf", "deal_month"],
    "sale": ["status", "size_sqft", "price_gbp", "yield_pct", "deal_month"],
}
NUMBER_FIELDS = {"size_sqft", "rent_psf", "price_gbp", "yield_pct"}

# Two addresses can be the same property if they share at least this part of the gold address's words.
MIN_SHARED_WORDS = 0.6


# ---------- Load the data ----------

def load_gold():
    """Read the gold set. Empty cells become None, and number columns become numbers."""
    with open(GOLD_CSV, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="|"))
    for row in rows:
        row["page"] = int(row["page"])
        for field in ("deal_month", *NUMBER_FIELDS):
            row[field] = row[field] or None
            if field in NUMBER_FIELDS and row[field] is not None:
                row[field] = float(row[field])
    return rows


def load_predictions(gold):
    """Read Claude's accepted deals, but only from the pages that are in the gold set."""
    gold_pages = {(row["document"], row["page"]) for row in gold}
    predictions = []
    for document in sorted({row["document"] for row in gold}):
        path = DEALS_DIR / f"{document}.json"
        if not path.exists():
            raise SystemExit(f"{path} is missing. Run extract_deals.py first.")
        for deal in json.loads(path.read_text(encoding="utf-8"))["accepted"]:
            if (document, deal["page"]) in gold_pages:
                predictions.append({**deal, "document": document})
    return predictions


# ---------- Match Claude's deals to the gold deals ----------

def words(address):
    """'Unit 2, Metropolitan Park' -> {'unit', '2', 'metropolitan', 'park'}"""
    return set(re.findall(r"[a-z0-9]+", address.lower()))


def same_value(a, b):
    """True if two values are equal. Numbers may differ by a tiny rounding error."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 0.005
    return a == b


def match_score(gold, deal):
    """How likely is it that these are the same deal? 0 means they can't be."""
    if any(gold[key] != deal[key] for key in ("document", "page", "deal_type")):
        return 0
    gold_words = words(gold["address_text"])
    shared = len(gold_words & words(deal["address_text"])) / len(gold_words)
    if shared < MIN_SHARED_WORDS:
        return 0
    return shared + sum(same_value(gold[f], deal[f]) for f in FIELDS[gold["deal_type"]])


def match_deals(gold, predictions):
    """Pair each gold deal with at most one of Claude's deals, best matches first."""
    scored = [(match_score(g, p), i, j) for i, g in enumerate(gold) for j, p in enumerate(predictions)]
    pairs, used_gold, used_pred = [], set(), set()
    for score, i, j in sorted(scored, reverse=True):
        if score > 0 and i not in used_gold and j not in used_pred:
            pairs.append((gold[i], predictions[j]))
            used_gold.add(i)
            used_pred.add(j)
    missed = [g for i, g in enumerate(gold) if i not in used_gold]
    extra = [p for j, p in enumerate(predictions) if j not in used_pred]
    return pairs, missed, extra


# ---------- Report ----------

def show(name, right, total):
    """Print one line of the report, e.g. 'recall   27 of 28   96%'."""
    percent = f"{right / total:.0%}" if total else "-"
    print(f"  {name:<12} {right:>3} of {total:<3} {percent:>5}")


def main():
    gold = load_gold()
    predictions = load_predictions(gold)
    pairs, missed, extra = match_deals(gold, predictions)

    print("Finding deals")
    show("recall", len(pairs), len(gold))
    show("precision", len(pairs), len(predictions))

    print("\nFields, for the deals it found")
    mistakes = []
    for field in ("status", "size_sqft", "rent_psf", "price_gbp", "yield_pct", "deal_month"):
        relevant = [(g, p) for g, p in pairs if field in FIELDS[g["deal_type"]]]
        wrong = [(g, p) for g, p in relevant if not same_value(g[field], p[field])]
        show(field, len(relevant) - len(wrong), len(relevant))
        mistakes += [f"{g['address_text']}: {field} should be {g[field]}, Claude said {p[field]}" for g, p in wrong]

    print("\nMistakes")
    for g in missed:
        mistakes.append(f"MISSED  {g['document']} p{g['page']}: {g['address_text']}")
    for p in extra:
        mistakes.append(f"EXTRA   {p['document']} p{p['page']}: {p['address_text']}")
    print("\n".join(f"  {m}" for m in mistakes) or "  none")


if __name__ == "__main__":
    main()
