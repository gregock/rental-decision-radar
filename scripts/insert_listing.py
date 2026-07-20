from pathlib import Path
import hashlib
import sqlite3


try:
    from db import get_connection
except ModuleNotFoundError:
    from scripts.db import get_connection


def generate_id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def insert_listing(raw_text: str, case_number: str | None):
    conn = get_connection()
    cur = conn.cursor()

    listing_id = case_number if case_number else generate_id(raw_text)

    cur.execute(
        "SELECT id FROM listings WHERE case_number = ?",
        (case_number,)
    )

    existing = cur.fetchone()

    if existing:
        # Note: 'last_seen_at' is not in the current listings schema.
        # We can update raw_text if we want, or just log.
        print("Existing (already seen):", case_number)

    else:
        cur.execute(
            """
            INSERT INTO listings (
                id,
                case_number,
                raw_text
            )
            VALUES (?, ?, ?)
            """,
            (
                listing_id,
                case_number,
                raw_text,
            ),
        )
        print("Inserted:", listing_id)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    # TEST DATA (pegamos uno de los tuyos)
    raw_text = """1 værelses lejlighed på 31 m² Else Alfelts Vej København S 8500 kr"""
    case_number = "5518254"

    insert_listing(raw_text, case_number)