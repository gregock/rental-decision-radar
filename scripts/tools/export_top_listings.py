from __future__ import annotations

from typing import List, Dict, Any
import json
import sys
import argparse
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.db import get_connection

def get_top_listings(limit: int = 15, db_path: str | Path | None = None) -> List[Dict[str, Any]]:
    """Fetch top candidates for notification based on specific selection rules."""
    conn = get_connection() if db_path is None else sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # selection rules
    # - status = 'new'
    # - score >= 25 
    # - (student_only = 0 OR student_only IS NULL)
    # - total_monthly IS NOT NULL
    # - sqm IS NOT NULL
    # - sqm >= 15
    # - url IS NOT NULL

    query = """
    SELECT *
    FROM listings
    WHERE status = 'new'
      AND score >= 25
      AND (student_only = 0 OR student_only IS NULL)
      AND total_monthly IS NOT NULL
      AND sqm IS NOT NULL
      AND sqm >= 15
      AND url IS NOT NULL
    ORDER BY score DESC
    LIMIT ?
    """

    try:
        cursor.execute(query, (limit,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as e:
        print(f"Database error during fetch: {e}")
        return []
    finally:
        conn.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--db-path", type=str, default=None)
    args = parser.parse_args()

    top = get_top_listings(limit=args.limit, db_path=args.db_path)

    # ensure pure JSON output to stdout (no logs)
    json.dump(top, sys.stdout, ensure_ascii=False)
