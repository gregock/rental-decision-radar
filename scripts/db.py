from __future__ import annotations
import sqlite3
from typing import Optional
from urllib.parse import urlparse, urlunparse

import pandas as pd
from scripts.config import db_path

DB_PATH = db_path()

LISTING_COLUMNS = [
    "id",
    "case_number",
    "title",
    "address",
    "postal_code",
    "city",
    "area",
    "housing_type",
    "sqm",
    "rooms",
    "floor_label",
    "floor_number",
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
    "lease_type",
    "lease_min_months",
    "lease_max_months",
    "available_from",
    "source_age_minutes",
    "monthly_rent",
    "aconto",
    "total_monthly",
    "deposit",
    "prepaid_rent",
    "move_in_price",
    "free_contact",
    "score",
    "status",
    "notes",
    "feedback_tags",
    "url",
    "normalized_url",
    "raw_text",
    "last_contact_at",
    "follow_up_at",
    "visit_at",
    "contact_channel",
    "contact_notes",
    "sent_message",
        "meeting_address",
]


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _add_column_if_not_exists(cursor: sqlite3.Cursor, table: str, column_sql: str, column_name: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column_sql}")
    except sqlite3.OperationalError:
        cursor.execute(f"PRAGMA table_info({table})")
        existing_columns = {row[1] for row in cursor.fetchall()}
        if column_name not in existing_columns:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_sql}")


def _backfill_normalized_urls(cursor: sqlite3.Cursor) -> None:
    cursor.execute("SELECT case_number, url FROM listings WHERE url IS NOT NULL AND normalized_url IS NULL")
    listing_updates = [
        (normalize_queue_url(row[1]), row[0])
        for row in cursor.fetchall()
        if row[1]
    ]
    if listing_updates:
        cursor.executemany(
            "UPDATE listings SET normalized_url = ? WHERE case_number = ?",
            listing_updates,
        )

    cursor.execute("SELECT id, url FROM ingest_queue WHERE url IS NOT NULL AND normalized_url IS NULL")
    queue_updates = [
        (normalize_queue_url(row[1]), row[0])
        for row in cursor.fetchall()
        if row[1]
    ]
    if queue_updates:
        cursor.executemany(
            "UPDATE ingest_queue SET normalized_url = ? WHERE id = ?",
            queue_updates,
        )


def _ensure_subscriber_feedback_schema(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriber_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subscriber_id INTEGER,
            contact_endpoint_id TEXT,
            kind TEXT NOT NULL DEFAULT 'feedback',
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subscriber_id) REFERENCES subscribers(id)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_subscriber_feedback_created_at ON subscriber_feedback(created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_subscriber_feedback_kind ON subscriber_feedback(kind)"
    )


def _ensure_subscriber_broadcast_schema(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriber_broadcasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT 'active',
            sender_label TEXT,
            target_count INTEGER NOT NULL DEFAULT 0,
            delivered_count INTEGER NOT NULL DEFAULT 0,
            failed_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriber_broadcast_deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            broadcast_id INTEGER NOT NULL,
            subscriber_id INTEGER,
            contact_endpoint_id TEXT,
            display_name TEXT,
            delivery_status TEXT NOT NULL,
            error_message TEXT,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (broadcast_id) REFERENCES subscriber_broadcasts(id),
            FOREIGN KEY (subscriber_id) REFERENCES subscribers(id)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_subscriber_broadcasts_created_at ON subscriber_broadcasts(created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_subscriber_broadcast_deliveries_broadcast_id ON subscriber_broadcast_deliveries(broadcast_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_subscriber_broadcast_deliveries_subscriber_id ON subscriber_broadcast_deliveries(subscriber_id)"
    )


def create_table() -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(listings)")
    existing_columns = {row[1] for row in cursor.fetchall()}
    additive_columns = {
        "status",
        "source_age_minutes",
        "url",
        "free_contact",
        "normalized_url",
        "notes",
        "feedback_tags",
        "last_contact_at",
        "follow_up_at",
        "visit_at",
        "contact_channel",
        "contact_notes",
    }
    base_required_columns = (set(LISTING_COLUMNS) - additive_columns) | {"created_at"}
    if existing_columns and not base_required_columns.issubset(existing_columns):
        # Make the legacy-rename migration safe to re-run if a prior attempt already created listings_legacy.
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='listings_legacy'"
        )
        legacy_exists = cursor.fetchone() is not None

        if not legacy_exists:
            cursor.execute("ALTER TABLE listings RENAME TO listings_legacy")
        else:
            # A previous run already created listings_legacy. Do not drop the current
            # listings table here; keep the migration idempotent and let additive
            # columns be handled below with ALTER TABLE ADD COLUMN.
            pass

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS listings (
            id TEXT PRIMARY KEY,
            case_number TEXT UNIQUE NOT NULL,
            title TEXT,
            address TEXT,
            postal_code TEXT,
            city TEXT,
            area TEXT,
            housing_type TEXT,
            sqm INTEGER,
            rooms REAL,
            floor_label TEXT,
            floor_number INTEGER,
            furnished INTEGER,
            shareable INTEGER,
            pets_allowed INTEGER,
            elevator INTEGER,
            senior_friendly INTEGER,
            student_only INTEGER,
            balcony INTEGER,
            parking INTEGER,
            dishwasher INTEGER,
            washing_machine INTEGER,
            dryer INTEGER,
            charging_station INTEGER,
            lease_type TEXT,
            lease_min_months INTEGER,
            lease_max_months INTEGER,
            available_from TEXT,
            source_age_minutes INTEGER,
            monthly_rent INTEGER,
            aconto INTEGER,
            total_monthly INTEGER,
            deposit INTEGER,
            prepaid_rent INTEGER,
            move_in_price INTEGER,
            free_contact INTEGER,
            score INTEGER,
            status TEXT DEFAULT 'new',
            notes TEXT,
            feedback_tags TEXT,
            url TEXT,
            normalized_url TEXT,
            raw_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute("PRAGMA table_info(listings)")
    current_columns = {row[1] for row in cursor.fetchall()}
    _add_column_if_not_exists(cursor, "listings", "url TEXT", "url")
    _add_column_if_not_exists(cursor, "listings", "status TEXT DEFAULT 'new'", "status")
    _add_column_if_not_exists(cursor, "listings", "free_contact INTEGER", "free_contact")
    _add_column_if_not_exists(cursor, "listings", "source_age_minutes INTEGER", "source_age_minutes")
    _add_column_if_not_exists(cursor, "listings", "normalized_url TEXT", "normalized_url")
    _add_column_if_not_exists(cursor, "listings", "notes TEXT", "notes")
    _add_column_if_not_exists(cursor, "listings", "feedback_tags TEXT", "feedback_tags")
    _add_column_if_not_exists(cursor, "listings", "last_contact_at TEXT", "last_contact_at")
    _add_column_if_not_exists(cursor, "listings", "follow_up_at TEXT", "follow_up_at")
    _add_column_if_not_exists(cursor, "listings", "visit_at TEXT", "visit_at")
    _add_column_if_not_exists(cursor, "listings", "contact_channel TEXT", "contact_channel")
    _add_column_if_not_exists(cursor, "listings", "contact_notes TEXT", "contact_notes")
    _add_column_if_not_exists(cursor, "listings", "sent_message TEXT", "sent_message")
    _add_column_if_not_exists(cursor, "listings", "meeting_address TEXT", "meeting_address")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ingest_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            normalized_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            error_message TEXT,
            case_number TEXT,
            source TEXT DEFAULT 'url',
            retry_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            started_at TIMESTAMP,
            finished_at TIMESTAMP
        )
        """
    )
    _add_column_if_not_exists(cursor, "ingest_queue", "normalized_url TEXT", "normalized_url")
    _add_column_if_not_exists(cursor, "ingest_queue", "retry_count INTEGER DEFAULT 0", "retry_count")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_listings_normalized_url ON listings(normalized_url)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_queue_normalized_url ON ingest_queue(normalized_url)"
    )
    _ensure_subscriber_feedback_schema(cursor)
    _ensure_subscriber_broadcast_schema(cursor)
    _backfill_normalized_urls(cursor)
    conn.commit()
    conn.close()


def fetch_listings() -> pd.DataFrame:
    create_table()
    conn = get_connection()
    try:
        return pd.read_sql_query(
            """
            SELECT case_number, title, address, city, area, sqm, rooms, monthly_rent,
                   aconto, total_monthly, deposit, prepaid_rent, move_in_price,
                   housing_type AS listing_type,
                   lease_type, available_from, floor_number, elevator, balcony, dishwasher, pets_allowed,
                   student_only, shareable, lease_min_months, lease_max_months,
                   free_contact,
                   score, status, notes, feedback_tags, url,
                   last_contact_at, follow_up_at, visit_at, contact_channel, contact_notes,
                   sent_message, meeting_address
            FROM listings
            ORDER BY created_at DESC, case_number DESC
            """,
            conn,
        )
    finally:
        conn.close()


def fetch_all_listings() -> pd.DataFrame:
    create_table()
    conn = get_connection()
    try:
        return pd.read_sql_query(
            """
            SELECT *
            FROM listings
            ORDER BY created_at DESC, case_number DESC
            """,
            conn,
        )
    finally:
        conn.close()


def update_listing_status(case_number: str, new_status: str) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE listings SET status = ? WHERE case_number = ?",
        (new_status, str(case_number)),
    )
    conn.commit()
    conn.close()


def update_listing_feedback(case_number: str, notes: Optional[str], feedback_tags: Optional[str]) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE listings SET notes = ?, feedback_tags = ? WHERE case_number = ?",
        (
            (notes or "").strip() or None,
            (feedback_tags or "").strip() or None,
            str(case_number),
        ),
    )
    conn.commit()
    conn.close()


def record_subscriber_feedback(
    subscriber_id: int,
    contact_endpoint_id: str,
    message: str,
    *,
    kind: str = "feedback",
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    clean_kind = (str(kind or "").strip().lower() or "feedback")[:32]
    clean_message = (str(message or "").strip() or "")[:4000]
    clean_chat_id = str(contact_endpoint_id or "").strip() or None

    if not clean_message:
        raise ValueError("feedback message is required")

    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    _ensure_subscriber_feedback_schema(cursor)
    cursor.execute(
        """
        INSERT INTO subscriber_feedback (
            subscriber_id,
            contact_endpoint_id,
            kind,
            message
        )
        VALUES (?, ?, ?, ?)
        """,
        (int(subscriber_id), clean_chat_id, clean_kind, clean_message),
    )
    conn.commit()
    feedback_id = int(cursor.lastrowid)
    if own_conn:
        conn.close()
    return feedback_id


def fetch_recent_subscriber_feedback(
    limit: int = 20,
    conn: Optional[sqlite3.Connection] = None,
) -> pd.DataFrame:
    own_conn = conn is None
    if own_conn:
        create_table()
        conn = get_connection()
    try:
        safe_limit = max(1, min(int(limit), 100))
        cursor = conn.execute("PRAGMA table_info(subscribers)")
        subscriber_columns = {str(row[1]) for row in cursor.fetchall()}
        signup_source_select = "s.signup_source" if "signup_source" in subscriber_columns else "NULL AS signup_source"
        return pd.read_sql_query(
            """
            SELECT
                f.id,
                f.created_at,
                f.kind,
                f.message,
                f.subscriber_id,
                f.contact_endpoint_id,
                s.display_name,
                {signup_source_select}
            FROM subscriber_feedback f
            LEFT JOIN subscribers s ON s.id = f.subscriber_id
            ORDER BY f.created_at DESC, f.id DESC
            LIMIT ?
            """.format(signup_source_select=signup_source_select),
            conn,
            params=(safe_limit,),
        )
    finally:
        if own_conn:
            conn.close()


def record_subscriber_broadcast(
    message: str,
    *,
    scope: str = "active",
    sender_label: Optional[str] = None,
    target_count: int = 0,
    delivered_count: int = 0,
    failed_count: int = 0,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    clean_message = (str(message or "").strip() or "")[:4000]
    clean_scope = (str(scope or "").strip().lower() or "active")[:32]
    clean_sender_label = (str(sender_label or "").strip() or None)

    if not clean_message:
        raise ValueError("broadcast message is required")

    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    _ensure_subscriber_broadcast_schema(cursor)
    cursor.execute(
        """
        INSERT INTO subscriber_broadcasts (
            message,
            scope,
            sender_label,
            target_count,
            delivered_count,
            failed_count
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            clean_message,
            clean_scope,
            clean_sender_label,
            int(target_count),
            int(delivered_count),
            int(failed_count),
        ),
    )
    conn.commit()
    broadcast_id = int(cursor.lastrowid)
    if own_conn:
        conn.close()
    return broadcast_id


def record_subscriber_broadcast_delivery(
    broadcast_id: int,
    *,
    subscriber_id: Optional[int],
    contact_endpoint_id: Optional[str],
    display_name: Optional[str],
    delivery_status: str,
    error_message: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    clean_status = (str(delivery_status or "").strip().lower() or "sent")[:32]
    clean_error_message = (str(error_message or "").strip() or None)
    clean_chat_id = (str(contact_endpoint_id or "").strip() or None)
    clean_display_name = (str(display_name or "").strip() or None)

    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    _ensure_subscriber_broadcast_schema(cursor)
    cursor.execute(
        """
        INSERT INTO subscriber_broadcast_deliveries (
            broadcast_id,
            subscriber_id,
            contact_endpoint_id,
            display_name,
            delivery_status,
            error_message
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            int(broadcast_id),
            int(subscriber_id) if subscriber_id is not None else None,
            clean_chat_id,
            clean_display_name,
            clean_status,
            clean_error_message,
        ),
    )
    conn.commit()
    delivery_id = int(cursor.lastrowid)
    if own_conn:
        conn.close()
    return delivery_id


def update_subscriber_broadcast_summary(
    broadcast_id: int,
    *,
    target_count: int,
    delivered_count: int,
    failed_count: int,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    _ensure_subscriber_broadcast_schema(cursor)
    cursor.execute(
        """
        UPDATE subscriber_broadcasts
        SET target_count = ?,
            delivered_count = ?,
            failed_count = ?
        WHERE id = ?
        """,
        (int(target_count), int(delivered_count), int(failed_count), int(broadcast_id)),
    )
    conn.commit()
    if own_conn:
        conn.close()


def fetch_recent_subscriber_broadcasts(
    limit: int = 20,
    conn: Optional[sqlite3.Connection] = None,
) -> pd.DataFrame:
    own_conn = conn is None
    if own_conn:
        create_table()
        conn = get_connection()
    try:
        safe_limit = max(1, min(int(limit), 100))
        return pd.read_sql_query(
            """
            SELECT
                id,
                created_at,
                scope,
                sender_label,
                target_count,
                delivered_count,
                failed_count,
                message
            FROM subscriber_broadcasts
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            conn,
            params=(safe_limit,),
        )
    finally:
        if own_conn:
            conn.close()


def update_listing_quick_schedule_fields(
    case_number: str,
    status: Optional[str] = None,
    last_contact_at: Optional[str] = None,
    follow_up_at: Optional[str] = None,
    visit_at: Optional[str] = None,
    contact_channel: Optional[str] = None,
    contact_notes: Optional[str] = None,
    sent_message: Optional[str] = None,
    meeting_address: Optional[str] = None,
) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    
    update_fields = []
    update_values = []

    if status is not None:
        update_fields.append("status = ?")
        update_values.append(status)
    if last_contact_at is not None:
        update_fields.append("last_contact_at = ?")
        update_values.append(last_contact_at)
    if follow_up_at is not None:
        update_fields.append("follow_up_at = ?")
        update_values.append(follow_up_at)
    if visit_at is not None:
        update_fields.append("visit_at = ?")
        update_values.append(visit_at)
    if contact_channel is not None:
        update_fields.append("contact_channel = ?")
        update_values.append(contact_channel)
    if contact_notes is not None:
        update_fields.append("contact_notes = ?")
        update_values.append(contact_notes)
    if sent_message is not None:
        update_fields.append("sent_message = ?")
        update_values.append(sent_message)
    if meeting_address is not None:
        update_fields.append("meeting_address = ?")
        update_values.append(meeting_address)

    if not update_fields:
        conn.close()
        return

    query = f"UPDATE listings SET {', '.join(update_fields)} WHERE case_number = ?"
    update_values.append(str(case_number))
    
    cursor.execute(query, tuple(update_values))
    conn.commit()
    conn.close()


def to_int_bool(value):
    if value is None:
        return None
    try:
        return int(bool(value))
    except (ValueError, TypeError):
        return None


def upsert_listing(parsed: dict, conn: Optional[sqlite3.Connection] = None) -> None:
    from rank import score_listing  # Avoid circular import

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

    listing = dict(parsed)
    listing["id"] = listing.get("id") or str(case_number)
    listing["case_number"] = str(case_number)
    listing["score"] = score_listing(listing)
    listing["normalized_url"] = (
        normalize_queue_url(listing["url"]) if listing.get("url") else None
    )

    # Dynamic value extraction based on LISTING_COLUMNS
    values = []
    for col in LISTING_COLUMNS:
        val = listing.get(col)
        # Apply type conversions for specific columns if needed
        if col in {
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
        }:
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


# --- QUEUE HELPERS ---


def add_url_to_queue(url: str) -> None:
    normalized_url = normalize_queue_url(url)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO ingest_queue (url, normalized_url, status) VALUES (?, ?, 'pending')",
        (url, normalized_url),
    )
    conn.commit()
    conn.close()


def normalize_queue_url(url: str) -> str:
    parsed = urlparse(url.strip())
    normalized_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            normalized_path,
            "",
            "",
            "",
        )
    )


def find_listing_by_url(url: str) -> Optional[dict]:
    normalized_url = normalize_queue_url(url)
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT case_number, url
        FROM listings
        WHERE normalized_url = ?
        LIMIT 1
        """,
        (normalized_url,),
    )
    row = cursor.fetchone()
    conn.close()
    return {"case_number": row["case_number"], "url": row["url"]} if row else None


def add_urls_to_queue(urls: list[str], conn: Optional[sqlite3.Connection] = None) -> int:
    if not urls:
        return 0

    try:
        from source_adapter import validate_listing_url
    except ModuleNotFoundError:
        from scripts.source_adapter import validate_listing_url

    normalized_pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for url in urls:
        normalized = normalize_queue_url(url)
        if not validate_listing_url(normalized):
            continue
        if normalized in seen:
            continue
        seen.add(normalized)
        normalized_pairs.append((url, normalized))

    if not normalized_pairs:
        return 0

    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    normalized_batch = [n for _, n in normalized_pairs]
    placeholders = ", ".join(["?"] * len(normalized_batch))
    queue_urls = {
        row[0]
        for row in cursor.execute(
            f"SELECT normalized_url FROM ingest_queue WHERE normalized_url IN ({placeholders})",
            normalized_batch,
        ).fetchall()
        if row[0]
    }
    listing_urls = {
        row[0]
        for row in cursor.execute(
            f"SELECT normalized_url FROM listings WHERE normalized_url IN ({placeholders})",
            normalized_batch,
        ).fetchall()
        if row[0]
    }
    known_urls = queue_urls | listing_urls

    new_pairs = [(orig, norm) for orig, norm in normalized_pairs if norm not in known_urls]
    if new_pairs:
        cursor.executemany(
            "INSERT INTO ingest_queue (url, normalized_url, status) VALUES (?, ?, 'pending')",
            new_pairs,
        )
        conn.commit()

    if own_conn:
        conn.close()
    return len(new_pairs)


def fetch_queue_items() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT * FROM ingest_queue ORDER BY created_at DESC",
            conn,
        )
    finally:
        conn.close()


def fetch_next_pending_queue_item(conn: Optional[sqlite3.Connection] = None) -> Optional[dict]:
    own_conn = conn is None
    conn = conn or get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM ingest_queue WHERE status = 'pending' ORDER BY created_at ASC LIMIT 1"
    )
    row = cursor.fetchone()
    if own_conn:
        conn.close()
    return dict(row) if row else None


def mark_queue_processing(queue_id: int, conn: Optional[sqlite3.Connection] = None) -> None:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE ingest_queue SET status = 'processing', started_at = CURRENT_TIMESTAMP WHERE id = ?",
        (queue_id,),
    )
    conn.commit()
    if own_conn:
        conn.close()


def mark_queue_done(queue_id: int, case_number: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> None:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_queue 
        SET status = 'done', finished_at = CURRENT_TIMESTAMP, case_number = ? 
        WHERE id = ?
        """,
        (case_number, queue_id),
    )
    conn.commit()
    if own_conn:
        conn.close()


def mark_queue_failed(queue_id: int, error_message: str, conn: Optional[sqlite3.Connection] = None) -> None:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_queue 
        SET status = 'failed', 
            finished_at = CURRENT_TIMESTAMP, 
            error_message = ?,
            retry_count = retry_count + 1
        WHERE id = ?
        """,
        (error_message, queue_id),
    )
    conn.commit()
    if own_conn:
        conn.close()


def reset_processing_queue_items(conn: Optional[sqlite3.Connection] = None) -> int:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_queue
        SET status = 'pending', started_at = NULL
        WHERE status = 'processing'
        """
    )
    reset_count = cursor.rowcount
    if own_conn:
        conn.commit()
        conn.close()
    return reset_count


def retry_failed_queue_items(conn: Optional[sqlite3.Connection] = None) -> int:
    own_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_queue
        SET status = 'pending', started_at = NULL, error_message = NULL
        WHERE status = 'failed'
        """
    )
    retry_count = cursor.rowcount
    if own_conn:
        conn.commit()
        conn.close()
    return retry_count


# --- SEARCH SOURCES HELPERS ---


def fetch_search_sources() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT id, name, url, is_active FROM search_sources ORDER BY id DESC",
            conn,
        )
    finally:
        conn.close()


def add_search_source(name: str, url: str, is_active: bool = True) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO search_sources (name, url, is_active) VALUES (?, ?, ?)",
        (name, url, 1 if is_active else 0),
    )
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    return last_id


def delete_search_source(source_id: int) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM search_sources WHERE id = ?", (source_id,))
    conn.commit()
    conn.close()


def update_search_source_active(source_id: int, is_active: bool) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE search_sources SET is_active = ? WHERE id = ?",
        (1 if is_active else 0, source_id),
    )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    create_table()
    print(f"DB initialized at: {DB_PATH}")
