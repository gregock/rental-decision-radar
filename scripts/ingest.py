from __future__ import annotations
import hashlib
import sqlite3
import sys
from pathlib import Path
from typing import Optional

try:
    from db import LISTING_COLUMNS, create_table, get_connection, normalize_queue_url, to_int_bool
    from parser import parse_listing, split_listings
    from rank import score_listing
    from source_adapter import derive_listing_type_from_url
except ModuleNotFoundError:
    from scripts.db import LISTING_COLUMNS, create_table, get_connection, normalize_queue_url, to_int_bool
    from scripts.parser import parse_listing, split_listings
    from scripts.rank import score_listing
    from scripts.source_adapter import derive_listing_type_from_url


def upsert_listing(parsed: dict, conn: Optional[sqlite3.Connection] = None) -> None:
    own_conn = conn is None
    if own_conn:
        create_table()
        conn = get_connection()
    cursor = conn.cursor()

    case_number = parsed.get("case_number")
    if not case_number:
        if own_conn:
            conn.close()
        raise ValueError("Listing missing case_number")

    # Prepare listing data
    listing = dict(parsed)

    # URL-based housing_type classification (Primary signal)
    url = listing.get("url")
    if url:
        url_type = derive_listing_type_from_url(url)
        if url_type != "unknown":
            print(f"[TYPE] url={url} → housing_type={url_type}")
            listing["housing_type"] = url_type

    listing["id"] = listing.get("id") or str(case_number)
    listing["case_number"] = str(case_number)
    listing["score"] = score_listing(listing)
    listing["normalized_url"] = (
        normalize_queue_url(listing["url"]) if listing.get("url") else None
    )

    # Dynamic value extraction based on LISTING_COLUMNS
    values = []
    bool_columns = {
        "furnished",
        "shareable",
        "pets_allowed",
        "elevator",
        "senior_friendly",
        "student_only",
        "balcony",
        "parking",
        "dishwasher",
        "washing_machine",
        "dryer",
        "charging_station",
        "free_contact",
    }
    
    for col in LISTING_COLUMNS:
        val = listing.get(col)
        if col in bool_columns:
            val = to_int_bool(val)
        elif col == "status":
            val = val or "new"
        values.append(val)

    placeholders = ", ".join(["?"] * len(LISTING_COLUMNS))
    
    # Identify manual fields to preserve
    manual_fields = {
        "status",
        "notes",
        "feedback_tags",
        "last_contact_at",
        "follow_up_at",
        "visit_at",
        "contact_channel",
        "contact_notes",
    }
    
    update_parts = []
    for col in LISTING_COLUMNS:
        if col in {"id", "case_number"}:
            continue
        
        if col in manual_fields:
            if col == "status":
                # Preserve status if it's not 'new'
                update_parts.append(
                    "status = CASE WHEN listings.status IS NOT NULL AND listings.status != 'new' THEN listings.status ELSE excluded.status END"
                )
            else:
                # Prefer existing manual feedback over new (likely null) ingest data
                update_parts.append(f"{col} = COALESCE(listings.{col}, excluded.{col})")
        else:
            # For automated fields, prefer NEW data from excluded
            update_parts.append(f"{col} = excluded.{col}")
            
    update_clause = ", ".join(update_parts)
    
    query = f"""
        INSERT INTO listings ({", ".join(LISTING_COLUMNS)})
        VALUES ({placeholders})
        ON CONFLICT(case_number) DO UPDATE SET {update_clause}
    """
    
    cursor.execute(query, values)
    conn.commit()
    if own_conn:
        conn.close()


def has_meaningful_listing_data(parsed: dict) -> bool:
    meaningful_fields = [
        parsed.get("sqm"),
        parsed.get("monthly_rent"),
        parsed.get("total_monthly"),
        parsed.get("address"),
    ]
    return any(value not in (None, "", []) for value in meaningful_fields)


def generate_fallback_case_number(parsed: dict) -> str:
    primary_parts = [
        str(parsed.get("url") or ""),
        str(parsed.get("address") or ""),
        str(parsed.get("city") or ""),
        str(parsed.get("sqm") or ""),
        str(parsed.get("monthly_rent") or ""),
        str(parsed.get("total_monthly") or ""),
    ]
    if any(part for part in primary_parts):
        seed = "|".join(primary_parts)
    else:
        seed = str(parsed.get("raw_text") or "")
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()


def ingest_text(raw_text: str, url: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> dict:
    own_conn = conn is None
    if own_conn:
        create_table()
        conn = get_connection()
    listings = split_listings(raw_text)
    if not listings:
        listings = [raw_text]
    assign_url = url if len(listings) == 1 else None

    summary = {"processed": 0, "skipped": 0, "case_numbers": [], "messages": []}
    for index, listing_text in enumerate(listings, start=1):
        parsed = parse_listing(listing_text)
        parsed["url"] = assign_url or None
        case_number = parsed.get("case_number")
        if not case_number:
            if has_meaningful_listing_data(parsed):
                case_number = generate_fallback_case_number(parsed)
                parsed["case_number"] = case_number
            else:
                summary["skipped"] += 1
                summary["messages"].append(f"[{index}] Skipped: no case_number found")
                continue
        upsert_listing(parsed, conn=conn)
        summary["processed"] += 1
        summary["case_numbers"].append(case_number)
        summary["messages"].append(f"[{index}] Processed case {case_number}")
    if own_conn:
        conn.close()
    return summary


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python scripts/ingest.py <path_to_txt>")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    if not input_path.exists():
        print(f"File not found: {input_path}")
        sys.exit(1)

    raw_text = input_path.read_text(encoding="utf-8")
    summary = ingest_text(raw_text)
    for message in summary["messages"]:
        print(message)
    if summary["processed"] == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
