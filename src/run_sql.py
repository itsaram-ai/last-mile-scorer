"""Run every query in a .sql file against data/scorer.db and print each result as a table.

Usage:  python src/run_sql.py sql/practice.sql
"""
import sqlite3
import sys

import pandas as pd

DB_PATH = "data/scorer.db"


def split_queries(sql_text):
    """Split a file into (title, query) pairs. A new query starts at each '-- Qn:' line."""
    blocks = []
    for line in sql_text.splitlines():
        if line.startswith("-- Q"):                    # a title line starts a new query
            blocks.append([line.strip("- ").strip(), ""])
        elif blocks:                                   # lines before the first title are skipped
            blocks[-1][1] += line + "\n"
    return [(title, query.strip().rstrip(";")) for title, query in blocks]


def main():
    sql_file = sys.argv[1]
    with open(sql_file, encoding="utf-8") as f:
        queries = split_queries(f.read())

    conn = sqlite3.connect(DB_PATH)
    pd.set_option("display.width", 200)
    for title, query in queries:
        print("\n" + title)
        print(pd.read_sql_query(query, conn).to_string(index=False))
    conn.close()


if __name__ == "__main__":
    main()
