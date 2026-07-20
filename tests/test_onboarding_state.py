import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.onboarding_state import (
    ensure_onboarding_schema,
    get_onboarding_state,
    reset_onboarding_state,
    upsert_onboarding_state,
)


def test_schema_creation_is_idempotent(tmp_path):
    db_path = tmp_path / "onboarding.db"
    conn = sqlite3.connect(db_path)

    ensure_onboarding_schema(conn)
    ensure_onboarding_schema(conn)

    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='subscriber_onboarding_state'"
    ).fetchone()
    assert table is not None

    columns = {row[1] for row in conn.execute("PRAGMA table_info(subscriber_onboarding_state)").fetchall()}
    expected = {
        "subscriber_id",
        "state",
        "current_step",
        "answers_json",
        "version",
        "started_at",
        "updated_at",
        "completed_at",
        "last_command",
    }
    assert expected.issubset(columns)

    conn.close()


def test_default_state_is_created_read_correctly(tmp_path):
    db_path = tmp_path / "onboarding_default.db"
    conn = sqlite3.connect(db_path)

    state = get_onboarding_state(conn, 42)

    assert state["subscriber_id"] == 42
    assert state["state"] == "not_started"
    assert state["current_step"] is None
    assert state["answers_json"] == "{}"
    assert state["version"] == 1
    assert state["completed_at"] is None

    conn.close()


def test_upsert_updates_current_step_and_answers_json(tmp_path):
    db_path = tmp_path / "onboarding_upsert.db"
    conn = sqlite3.connect(db_path)

    upsert_onboarding_state(
        conn,
        7,
        state="in_progress",
        current_step="max_price",
        answers_json={"housing_types": ["apartment", "room"]},
        started_at="2026-05-20T10:00:00Z",
        updated_at="2026-05-20T10:01:00Z",
        last_command="/setup",
    )
    conn.commit()

    state = get_onboarding_state(conn, 7)

    assert state["state"] == "in_progress"
    assert state["current_step"] == "max_price"
    assert state["answers_json"] == '{"housing_types":["apartment","room"]}'
    assert state["started_at"] == "2026-05-20T10:00:00Z"
    assert state["updated_at"] == "2026-05-20T10:01:00Z"
    assert state["last_command"] == "/setup"

    conn.close()


def test_reset_clears_answers_and_returns_to_not_started(tmp_path):
    db_path = tmp_path / "onboarding_reset.db"
    conn = sqlite3.connect(db_path)

    upsert_onboarding_state(
        conn,
        9,
        state="in_progress",
        current_step="min_sqm",
        answers_json={"max_price": 12000},
        version=3,
        started_at="2026-05-20T10:00:00Z",
        updated_at="2026-05-20T10:01:00Z",
        last_command="/resume",
    )
    conn.commit()

    reset_onboarding_state(conn, 9)
    conn.commit()

    state = get_onboarding_state(conn, 9)
    assert state["state"] == "not_started"
    assert state["current_step"] is None
    assert state["answers_json"] == "{}"
    assert state["version"] == 1
    assert state["started_at"] is None
    assert state["updated_at"] is None
    assert state["completed_at"] is None
    assert state["last_command"] is None

    conn.close()


def test_completed_state_can_store_completed_at(tmp_path):
    db_path = tmp_path / "onboarding_completed.db"
    conn = sqlite3.connect(db_path)

    upsert_onboarding_state(
        conn,
        11,
        state="completed",
        current_step=None,
        answers_json={"min_score": 15},
        completed_at="2026-05-20T11:00:00Z",
        updated_at="2026-05-20T11:00:00Z",
    )
    conn.commit()

    state = get_onboarding_state(conn, 11)
    assert state["state"] == "completed"
    assert state["completed_at"] == "2026-05-20T11:00:00Z"
    assert state["answers_json"] == '{"min_score":15}'

    conn.close()
