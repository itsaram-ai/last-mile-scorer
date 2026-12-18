"""Add latitude and longitude to every site, using the free postcodes.io service.

Usage:  python src/geocode_sites.py

What it does:
  1. Finds the distinct postcodes of sites that have no coordinates yet.
  2. Looks each one up in a local cache file first (data/cache/postcodes.json).
  3. Sends the rest to postcodes.io in batches of 100 and saves every answer to the cache.
  4. For postcodes it doesn't recognise, tries the 'terminated postcodes' lookup
     (retired postcodes keep their old location there).
  5. Writes lat/lon into the `sites` table and prints a summary.
Safe to run again: it only asks for postcodes it has never asked about before.
"""
import json
import sqlite3
import time
from pathlib import Path

import requests

DB_PATH = Path("data/scorer.db")
CACHE_PATH = Path("data/cache/postcodes.json")
API_URL = "https://api.postcodes.io/postcodes"   # bulk lookup: POST up to 100 postcodes at once
TERMINATED_URL = "https://api.postcodes.io/terminated_postcodes/"   # one retired postcode per request
BATCH_SIZE = 100
PAUSE_SECONDS = 0.2      # a short pause between batches, to be polite to a free service
MAX_RETRIES = 3


def load_cache():
    """Read the cache file into a dict {postcode: [lat, lon] or None}. Empty dict if no file yet."""
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text())
    return {}


def save_cache(cache):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=0))


def lookup_batch(postcodes):
    """Ask postcodes.io about up to 100 postcodes. Returns {postcode: [lat, lon] or None}.
    None means postcodes.io doesn't know it (e.g. a postcode that has since been retired)."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.post(API_URL, json={"postcodes": postcodes}, timeout=30)
            response.raise_for_status()                    # turn HTTP errors (500, 429...) into exceptions
            break
        except requests.RequestException as error:
            if attempt == MAX_RETRIES:
                raise
            wait = 2 ** attempt                            # back off: 2s, then 4s
            print(f"  request failed ({error}); retrying in {wait}s")
            time.sleep(wait)

    answers = {}
    for item in response.json()["result"]:
        found = item["result"]                             # None when the postcode isn't recognised
        answers[item["query"]] = [found["latitude"], found["longitude"]] if found else None
    return answers


def lookup_terminated(postcode):
    """Look up one retired postcode. Returns [lat, lon], or "unknown" if postcodes.io has no record at all.
    ("unknown" is different from None in the cache: None = not tried here yet, "unknown" = tried, nothing found.)"""
    response = requests.get(TERMINATED_URL + postcode.replace(" ", ""), timeout=30)
    if response.status_code == 404:                       # 404 = not a terminated postcode either
        return "unknown"
    response.raise_for_status()
    found = response.json()["result"]
    return [found["latitude"], found["longitude"]]


def main():
    conn = sqlite3.connect(DB_PATH)
    postcodes = [row[0] for row in conn.execute(
        "SELECT DISTINCT postcode FROM sites WHERE postcode IS NOT NULL AND lat IS NULL"
    )]
    print(f"{len(postcodes):,} distinct postcodes need coordinates")

    cache = load_cache()
    to_ask = [p for p in postcodes if p not in cache]
    print(f"{len(postcodes) - len(to_ask):,} already in the cache, {len(to_ask):,} to look up")

    for start in range(0, len(to_ask), BATCH_SIZE):
        batch = to_ask[start:start + BATCH_SIZE]
        cache.update(lookup_batch(batch))
        save_cache(cache)                                  # save after every batch, so a crash loses nothing
        print(f"  looked up {start + len(batch):,} / {len(to_ask):,}")
        time.sleep(PAUSE_SECONDS)

    # Second pass: postcodes the bulk lookup didn't recognise may simply have been retired.
    retired = [p for p in postcodes if cache.get(p) is None]
    if retired:
        print(f"\nTrying {len(retired):,} unrecognised postcodes as retired (terminated) postcodes")
        for i, postcode in enumerate(retired, start=1):
            cache[postcode] = lookup_terminated(postcode)
            if i % 50 == 0 or i == len(retired):
                save_cache(cache)
                print(f"  checked {i:,} / {len(retired):,}")
            time.sleep(PAUSE_SECONDS)

    # Write the coordinates into the table.
    wanted = set(postcodes)                                # a set makes "pc in wanted" instant
    updates = [(ll[0], ll[1], pc) for pc, ll in cache.items() if isinstance(ll, list) and pc in wanted]
    conn.executemany("UPDATE sites SET lat = ?, lon = ? WHERE postcode = ?", updates)
    # Postcodes that place a London site outside London are data errors: blank them out.
    conn.execute("""UPDATE sites SET lat = NULL, lon = NULL
                    WHERE lat IS NOT NULL
                      AND NOT (lat BETWEEN 51.28 AND 51.70 AND lon BETWEEN -0.52 AND 0.34)""")
    conn.commit()

    with_coords, total = conn.execute("SELECT COUNT(lat), COUNT(*) FROM sites").fetchone()
    unknown = sorted(p for p in postcodes if not isinstance(cache.get(p), list))
    conn.close()

    print(f"\n{with_coords:,} of {total:,} sites now have coordinates ({with_coords / total:.1%})")
    if unknown:
        print(f"{len(unknown):,} postcodes not recognised, e.g.: {', '.join(unknown[:10])}")


if __name__ == "__main__":
    main()
