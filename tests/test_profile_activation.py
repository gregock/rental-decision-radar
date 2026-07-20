import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.onboarding_state import ensure_onboarding_schema, upsert_onboarding_state
from scripts.profile_activation import activate_completed_onboarding_profile


def _init_subscribers(conn: sqlite3.Connection):
    conn.execute(
        """
        CREATE TABLE subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_endpoint_id TEXT UNIQUE,
            contact_handle TEXT,
            display_name TEXT,
            tier TEXT NOT NULL DEFAULT 'free',
            is_active INTEGER NOT NULL DEFAULT 1,
            profile_id TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )


def _valid_final_profile(subscriber_id: int) -> dict:
    return {
        "profile_id": f"user_{subscriber_id}",
        "notification": {
            "allowed_housing_types": ["apartment", "room"],
            "max_price": 12000,
            "max_move_in": 50000,
            "min_score": 0,
            "min_sqm": 20,
            "include_student_only": False,
        },
    }


def test_activation_fails_when_onboarding_not_completed(tmp_path):
    conn = sqlite3.connect(tmp_path / "not_completed.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (1, '1', 'default')")
    upsert_onboarding_state(conn, 1, state="in_progress", current_step="min_score", answers_json={})
    conn.commit()

    result = activate_completed_onboarding_profile(conn, 1, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "onboarding_not_completed"
    assert not (tmp_path / "profiles" / "user_1.json").exists()
    conn.close()


def test_activation_fails_when_final_profile_missing(tmp_path):
    conn = sqlite3.connect(tmp_path / "missing_final.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (2, '2', 'default')")
    upsert_onboarding_state(conn, 2, state="completed", current_step=None, answers_json={"foo": "bar"})
    conn.commit()

    result = activate_completed_onboarding_profile(conn, 2, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "final_profile_missing"
    conn.close()


def test_activation_fails_on_profile_id_mismatch(tmp_path):
    conn = sqlite3.connect(tmp_path / "mismatch.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (3, '3', 'default')")
    bad = _valid_final_profile(3)
    bad["profile_id"] = "user_999"
    upsert_onboarding_state(conn, 3, state="completed", current_step=None, answers_json={"final_profile": bad})
    conn.commit()

    result = activate_completed_onboarding_profile(conn, 3, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "profile_id_mismatch"
    conn.close()


def test_activation_writes_profile_and_updates_subscriber(tmp_path):
    conn = sqlite3.connect(tmp_path / "ok.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (4, '4', 'default')")
    final_profile = _valid_final_profile(4)
    upsert_onboarding_state(conn, 4, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    result = activate_completed_onboarding_profile(conn, 4, profiles_dir=profiles_dir)
    conn.commit()

    assert result["success"] is True
    profile_path = profiles_dir / "user_4.json"
    assert profile_path.exists()
    saved = json.loads(profile_path.read_text(encoding="utf-8"))
    assert saved["profile_id"] == "user_4"

    db_profile = conn.execute("SELECT profile_id FROM subscribers WHERE id = 4").fetchone()[0]
    assert db_profile == "user_4"
    conn.close()


def test_activation_does_not_overwrite_reserved_profiles(tmp_path):
    conn = sqlite3.connect(tmp_path / "reserved.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (5, '5', 'default')")
    final_profile = _valid_final_profile(5)
    final_profile["profile_id"] = "baseline"
    upsert_onboarding_state(conn, 5, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    result = activate_completed_onboarding_profile(conn, 5, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "reserved_profile_id"
    conn.close()


def test_activation_is_idempotent(tmp_path):
    conn = sqlite3.connect(tmp_path / "idempotent.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (6, '6', 'default')")
    final_profile = _valid_final_profile(6)
    upsert_onboarding_state(conn, 6, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    first = activate_completed_onboarding_profile(conn, 6, profiles_dir=profiles_dir)
    conn.commit()
    second = activate_completed_onboarding_profile(conn, 6, profiles_dir=profiles_dir)
    conn.commit()

    assert first["success"] is True
    assert second["success"] is True
    assert (profiles_dir / "user_6.json").exists()
    db_profile = conn.execute("SELECT profile_id FROM subscribers WHERE id = 6").fetchone()[0]
    assert db_profile == "user_6"
    conn.close()


def test_file_write_failure_does_not_update_db(tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "file_fail.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (7, '7', 'default')")
    final_profile = _valid_final_profile(7)
    upsert_onboarding_state(conn, 7, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    import scripts.profile_activation as pa

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pa, "_atomic_write_profile_json", _boom)

    result = activate_completed_onboarding_profile(conn, 7, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "file_write_failed"
    db_profile = conn.execute("SELECT profile_id FROM subscribers WHERE id = 7").fetchone()[0]
    assert db_profile == "default"
    conn.close()


def test_invalid_final_profile_does_not_update_db(tmp_path):
    conn = sqlite3.connect(tmp_path / "invalid_profile.db")
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (8, '8', 'default')")
    final_profile = _valid_final_profile(8)
    final_profile["notification"]["allowed_housing_types"] = ["castle"]
    upsert_onboarding_state(conn, 8, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    result = activate_completed_onboarding_profile(conn, 8, profiles_dir=tmp_path / "profiles")

    assert result["success"] is False
    assert result["reason"] == "validation_failed"
    db_profile = conn.execute("SELECT profile_id FROM subscribers WHERE id = 8").fetchone()[0]
    assert db_profile == "default"
    conn.close()


def test_db_update_failure_reports_failure_and_leaves_file(tmp_path):
    conn = sqlite3.connect(tmp_path / "db_fail.db")
    # No subscribers table on purpose => DB update fails after file write.
    ensure_onboarding_schema(conn)
    final_profile = _valid_final_profile(9)
    upsert_onboarding_state(conn, 9, state="completed", current_step=None, answers_json={"final_profile": final_profile})
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    result = activate_completed_onboarding_profile(conn, 9, profiles_dir=profiles_dir)

    assert result["success"] is False
    assert result["reason"] == "db_update_failed"
    assert (profiles_dir / "user_9.json").exists()
    conn.close()
