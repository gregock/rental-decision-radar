from __future__ import annotations

import sqlite3
from typing import Optional

def ensure_runtime_state_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )


def get_runtime_state(conn: sqlite3.Connection, key: str, default: Optional[str] = None) -> Optional[str]:
    ensure_runtime_state_schema(conn)
    row = conn.execute("SELECT value FROM runtime_state WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    return str(row[0])


def set_runtime_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    ensure_runtime_state_schema(conn)
    conn.execute(
        """
        INSERT INTO runtime_state (key, value, updated_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = datetime('now')
        """,
        (key, str(value)),
    )


def increment_runtime_state_counter(conn: sqlite3.Connection, key: str, delta: int = 1) -> int:
    ensure_runtime_state_schema(conn)
    current_raw = get_runtime_state(conn, key, default="0")
    try:
        current = int(str(current_raw or "0"))
    except (TypeError, ValueError):
        current = 0
    next_value = current + int(delta)
    set_runtime_state(conn, key, str(next_value))
    return next_value


def get_runtime_state_snapshot(conn: sqlite3.Connection, prefix: str | None = None) -> dict[str, str]:
    ensure_runtime_state_schema(conn)
    if prefix:
        rows = conn.execute(
            "SELECT key, value FROM runtime_state WHERE key LIKE ? ORDER BY key",
            (f"{prefix}%",),
        ).fetchall()
    else:
        rows = conn.execute("SELECT key, value FROM runtime_state ORDER BY key").fetchall()
    return {str(row[0]): str(row[1]) for row in rows}

