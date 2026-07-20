import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.runtime_state import (
    ensure_runtime_state_schema,
    get_runtime_state_snapshot,
    get_runtime_state,
    increment_runtime_state_counter,
    set_runtime_state,
)


def test_schema_creation_is_idempotent(tmp_path):
    conn = sqlite3.connect(tmp_path / "runtime_state.db")
    ensure_runtime_state_schema(conn)
    ensure_runtime_state_schema(conn)

    table = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='runtime_state'").fetchone()
    assert table is not None
    conn.close()


def test_set_get_runtime_state(tmp_path):
    conn = sqlite3.connect(tmp_path / "runtime_state_kv.db")
    set_runtime_state(conn, "k", "v")
    conn.commit()

    assert get_runtime_state(conn, "k") == "v"
    assert get_runtime_state(conn, "missing", default="d") == "d"
    conn.close()


def test_runtime_state_counter_increment_and_snapshot(tmp_path):
    conn = sqlite3.connect(tmp_path / "runtime_state_counter.db")
    v1 = increment_runtime_state_counter(conn, "queue_processed_total", 2)
    v2 = increment_runtime_state_counter(conn, "queue_processed_total", 3)
    conn.commit()

    assert v1 == 2
    assert v2 == 5

    snapshot = get_runtime_state_snapshot(conn, prefix="queue_")
    assert snapshot["queue_processed_total"] == "5"
    conn.close()
