import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.onboarding_state import ensure_onboarding_schema, upsert_onboarding_state
from scripts.tools import audit_profile_consistency as audit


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
            updated_at TEXT,
            notification_started_at TEXT
        )
        """
    )


def _write_profile(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _profile(subscriber_id: int, *, balcony: str = "any") -> dict:
    payload = {
        "profile_id": f"user_{subscriber_id}",
        "notification": {
            "allowed_housing_types": ["apartment"],
            "max_price": 12000,
            "max_move_in": 60000,
            "min_score": 1,
            "min_sqm": 20,
            "include_student_only": False,
        },
        "preferences": {
            "areas": {"include": [], "exclude": []},
            "amenities": {} if balcony == "any" else {"balcony": balcony},
            "floor": [],
            "rooms": {"min": None, "max": None},
            "availability": "any",
            "lease": {"min": None, "max": None, "unlimited": False},
        },
    }
    return payload


def test_audit_profile_consistency_reports_clean_state(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "audit.db"
    profiles_dir = tmp_path / "profiles"

    conn = sqlite3.connect(db_path)
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (1, '1', 'user_1')")
    upsert_onboarding_state(conn, 1, state="completed", current_step=None, answers_json={"final_profile": _profile(1)})
    conn.commit()
    conn.close()

    _write_profile(profiles_dir / "user_1.json", _profile(1))

    monkeypatch.setattr(audit, "DB_PATH", db_path)
    monkeypatch.setattr(sys, "argv", ["audit_profile_consistency", "--db-path", str(db_path), "--profiles-dir", str(profiles_dir)])

    code = audit.main()
    output = capsys.readouterr().out

    assert code == 0
    assert "issues=none" in output


def test_audit_profile_consistency_detects_drift(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "audit_drift.db"
    profiles_dir = tmp_path / "profiles"

    conn = sqlite3.connect(db_path)
    _init_subscribers(conn)
    ensure_onboarding_schema(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (2, '2', 'user_2')")
    upsert_onboarding_state(conn, 2, state="completed", current_step=None, answers_json={"final_profile": _profile(2, balcony="required")})
    conn.commit()
    conn.close()

    _write_profile(profiles_dir / "user_2.json", _profile(2, balcony="any"))

    monkeypatch.setattr(audit, "DB_PATH", db_path)
    monkeypatch.setattr(sys, "argv", ["audit_profile_consistency", "--db-path", str(db_path), "--profiles-dir", str(profiles_dir)])

    code = audit.main()
    output = capsys.readouterr().out

    assert code == 1
    assert "onboarding_file_mismatch" in output


def test_audit_profile_consistency_skips_missing_subscribers_table(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "public.db"
    profiles_dir = tmp_path / "profiles"
    conn = sqlite3.connect(db_path)
    ensure_onboarding_schema(conn)
    conn.commit()
    conn.close()

    _write_profile(profiles_dir / "baseline.json", {
        "profile_id": "baseline",
        "notification": {
            "allowed_housing_types": ["apartment"],
            "max_price": 12000,
            "max_move_in": 60000,
            "min_score": 1,
            "min_sqm": 20,
            "include_student_only": False,
        },
        "preferences": {
            "areas": {"include": [], "exclude": []},
            "amenities": {},
            "floor": [],
            "rooms": {"min": None, "max": None},
            "availability": "any",
            "lease": {"min": None, "max": None, "unlimited": False},
        },
    })

    monkeypatch.setattr(audit, "DB_PATH", db_path)
    monkeypatch.setattr(sys, "argv", ["audit_profile_consistency", "--db-path", str(db_path), "--profiles-dir", str(profiles_dir)])

    code = audit.main()
    output = capsys.readouterr().out

    assert code == 0
    assert "subscribers=skipped|missing_subscribers_table" in output
    assert "profile=baseline|" in output
    assert "issues=none" in output
