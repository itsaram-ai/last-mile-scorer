"""Run the whole project with one command: from the raw files to the scored warehouses.

Usage:  python src/pipeline.py               (updates the database you already have)
        python src/pipeline.py --rebuild     (keeps the old database as a backup, and builds a new one)

What it does:
  1. Checks that the files you must download yourself are there.
  2. Creates the database if there isn't one.
  3. Runs every script in the right order, and stops at the first one that fails.
Steps that would be slow or cost something keep their old results: postcodes come from the cache,
and documents that Claude has already read are not sent again.
"""
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ---------- Settings ----------

DB_PATH = Path("data/scorer.db")
SCHEMA_SQL = Path("sql/schema.sql")

# What each script needs. The README says where to get these files.
NEEDED_FILES = [
    Path("data/raw/voa/uk-englandwales-ndr-2026-summaryvaluations-compiled-epoch-0005-baseline-csv.csv"),
    Path("data/raw/census/pcd_p001.csv"),
    Path("data/raw/census/codepo_gb/Data/CSV"),
    Path("data/raw/docs"),
    Path("data/clean/deal_locations.csv"),
]

# The order matters: each script uses what the ones above it saved.
STEPS = [
    ("load_sites.py", "Load the London warehouses"),
    ("geocode_sites.py", "Find their map positions"),
    ("checks.py", "Look for suspicious data"),
    ("load_population.py", "Load the population"),
    ("site_features.py", "Measure each warehouse's location"),
    ("extract_text.py", "Turn the PDFs into text"),
    ("extract_deals.py", "Ask Claude for the deals"),
    ("evaluate.py", "Measure how accurate Claude was"),
    ("load_deals.py", "Load the deals"),
    ("locate_deals.py", "Measure each deal's location"),
    ("regression.py", "Test whether location affects rent"),
    ("score_sites.py", "Score and rank the warehouses"),
]


# ---------- The main steps ----------

def missing_files(paths):
    """Return the paths that don't exist."""
    #   Return a list with only the paths that do not exist.
    #   Hint: path.exists() is True when a file or folder is there. Put `not` in front to turn it around.
    #   Hint: the shape is [item for item in items if ...], the same as in load_deals.py.
    return [path for path in paths if not path.exists()]


def back_up_database():
    """Rename the old database, so nothing is lost."""
    if DB_PATH.exists():
        backup = DB_PATH.with_name(f"scorer_backup_{datetime.now():%Y%m%d_%H%M%S}.db")
        DB_PATH.rename(backup)
        print(f"The old database is now {backup}")


def create_database():
    """Create the database with its empty tables, unless it is already there."""
    if DB_PATH.exists():
        return
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
    conn.close()
    print(f"Created {DB_PATH}")


def run_step(script):
    """Run one script and return True if it worked."""
    result = subprocess.run([sys.executable, f"src/{script}"])
    #   A program returns the number 0 when it worked, and another number when it failed. Return True if it worked.
    #   Hint: the number is in result.returncode. Compare it with 0 using ==. The comparison itself is already True or False.
    return result.returncode == 0


def main():
    missing = missing_files(NEEDED_FILES)
    if missing:
        print("These files are missing. The README says where to get them:")
        for path in missing:
            print(f"  {path}")
        sys.exit(1)

    if "--rebuild" in sys.argv:
        back_up_database()
    create_database()

    start = time.perf_counter()
    for number, (script, title) in enumerate(STEPS, start=1):
        print(f"\n===== {number} of {len(STEPS)}: {title} ({script}) =====", flush=True)
        if not run_step(script):
            print(f"\nStopped: {script} failed. Fix the error above, then run the pipeline again.")
            sys.exit(1)

    minutes = (time.perf_counter() - start) / 60
    print(f"\nAll {len(STEPS)} steps finished in {minutes:.1f} minutes. To see the map: streamlit run app.py")


if __name__ == "__main__":
    main()
