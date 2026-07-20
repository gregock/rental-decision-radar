

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

try:
    from db import get_connection
except ModuleNotFoundError:
    from scripts.db import get_connection

from scripts.parser import parse_listing
from scripts.rank import score_listing

TABLE_NAME = "listings"

PARSER_DERIVED_FIELDS = [
    "address",
    "city",
    "area",
    "sqm",
    "monthly_rent",
    "aconto",
    "total_monthly",
    "deposit",
    "prepaid_rent",
    "move_in_price",
    "available_from",
    "source_age_minutes",
    "free_contact",
    "elevator",
    "balcony",
    "dishwasher",
    "student_only",
    "shareable",
    "lease_type",
    "lease_min_months",
    "lease_max_months",
    "floor_number",
]

PRESERVED_FIELDS = {"case_number", "status"}


def _resolve_db_path() -> Path:
    if len(sys.argv) > 2:
        raise SystemExit("Usage: python scripts/reparse_listings.py [db_path]")
    if len(sys.argv) == 2:
        return Path(sys.argv[1]).expanduser().resolve()
    return DEFAULT_DB_PATH


def _normalize_db_value(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    return value


def _row_to_dict(cursor: sqlite3.Cursor, row: sqlite3.Row) -> dict[str, Any]:
    return {description[0]: row[idx] for idx, description in enumerate(cursor.description)}


def _get_existing_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    cursor = connection.execute(f"PRAGMA table_info({table_name})")
    return {row[1] for row in cursor.fetchall()}


def _build_updated_row(existing_row: dict[str, Any], parsed_row: dict[str, Any]) -> dict[str, Any]:
    updated = dict(existing_row)

    for field in PARSER_DERIVED_FIELDS:
        if field in parsed_row:
            updated[field] = parsed_row.get(field)

    for preserved in PRESERVED_FIELDS:
        updated[preserved] = existing_row.get(preserved)

    updated["score"] = score_listing(updated)
    return updated


def _row_changed(existing_row: dict[str, Any], updated_row: dict[str, Any], fields_to_compare: list[str]) -> bool:
    for field in fields_to_compare:
        if _normalize_db_value(existing_row.get(field)) != _normalize_db_value(updated_row.get(field)):
            return True
    return False


def main() -> None:
    connection = get_connection()
    connection.row_factory = sqlite3.Row

    existing_columns = _get_existing_columns(connection, TABLE_NAME)

    update_fields = [field for field in PARSER_DERIVED_FIELDS if field in existing_columns]
    if "score" in existing_columns:
        update_fields.append("score")

    select_cursor = connection.execute(
        f"SELECT * FROM {TABLE_NAME} WHERE raw_text IS NOT NULL AND TRIM(raw_text) != ''"
    )
    rows = select_cursor.fetchall()

    total = len(rows)
    updated_count = 0
    skipped_count = 0
    failed_count = 0

    if not rows:
        print("No listings with non-empty raw_text found.")
        connection.close()
        return

    print(f"Reparsing {total} listings from raw_text...")

    for index, row in enumerate(rows, start=1):
        try:
            row_dict = _row_to_dict(select_cursor, row)
            raw_text = row_dict.get("raw_text")
            if not isinstance(raw_text, str) or not raw_text.strip():
                skipped_count += 1
                continue

            parsed = parse_listing(raw_text)
            updated_row = _build_updated_row(row_dict, parsed)

            if not _row_changed(row_dict, updated_row, update_fields):
                if index % 100 == 0 or index == total:
                    print(f"[{index}/{total}] unchanged")
                continue

            set_clause = ", ".join(f"{field} = ?" for field in update_fields)
            values = [updated_row.get(field) for field in update_fields]
            values.append(row_dict["case_number"])

            connection.execute(
                f"UPDATE {TABLE_NAME} SET {set_clause} WHERE case_number = ?",
                values,
            )
            updated_count += 1

            if index % 100 == 0 or index == total:
                print(f"[{index}/{total}] updated={updated_count} failed={failed_count} skipped={skipped_count}")
        except Exception as exc:
            failed_count += 1
            identifier = row["case_number"] if "case_number" in row.keys() else f"row_{index}"
            print(f"[{index}/{total}] FAILED case_number={identifier}: {exc}")
            continue

    connection.commit()
    connection.close()

    print("Done.")
    print(f"Total processed: {total}")
    print(f"Rows updated: {updated_count}")
    print(f"Rows skipped: {skipped_count}")
    print(f"Rows failed: {failed_count}")


if __name__ == "__main__":
    main()
