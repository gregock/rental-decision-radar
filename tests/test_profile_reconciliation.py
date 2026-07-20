import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.profile_activation import find_orphaned_user_profiles, reconcile_user_profiles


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


def _write_profile(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _valid_user_profile(subscriber_id: int) -> dict:
    return {
        "profile_id": f"user_{subscriber_id}",
        "notification": {
            "allowed_housing_types": ["apartment"],
            "max_price": 12000,
            "max_move_in": 60000,
            "min_score": 0,
            "min_sqm": 20,
            "include_student_only": False,
        },
    }


def test_dry_run_detects_valid_orphan_and_does_not_modify_db(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon1.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (1, '1', '')")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_1.json", _valid_user_profile(1))

    report = reconcile_user_profiles(conn, profiles_dir=profiles_dir, dry_run=True)

    assert report["orphans_found"] == 1
    assert report["would_update"] == 1
    assert report["updated"] == 0

    current = conn.execute("SELECT profile_id FROM subscribers WHERE id = 1").fetchone()[0]
    assert str(current or "") == ""
    conn.close()


def test_apply_links_orphan_profile(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon2.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (2, '2', NULL)")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_2.json", _valid_user_profile(2))

    report = reconcile_user_profiles(conn, profiles_dir=profiles_dir, dry_run=False)
    conn.commit()

    assert report["updated"] == 1
    profile_id = conn.execute("SELECT profile_id FROM subscribers WHERE id = 2").fetchone()[0]
    assert profile_id == "user_2"
    conn.close()


def test_already_linked_profile_reported_separately(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon3.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (3, '3', 'user_3')")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_3.json", _valid_user_profile(3))

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert len(report["already_linked"]) == 1
    assert report["already_linked"][0] == "user_3.json"
    conn.close()


def test_conflicting_non_empty_profile_id_not_overwritten(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon4.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (4, '4', 'default')")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_4.json", _valid_user_profile(4))

    report = reconcile_user_profiles(conn, profiles_dir=profiles_dir, dry_run=False)
    conn.commit()

    assert len(report["conflicts"]) == 1
    profile_id = conn.execute("SELECT profile_id FROM subscribers WHERE id = 4").fetchone()[0]
    assert profile_id == "default"
    assert report["updated"] == 0
    conn.close()


def test_invalid_profile_json_skipped(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon5.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (5, '5', NULL)")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    (profiles_dir / "user_5.json").write_text("{invalid json", encoding="utf-8")

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert "user_5.json" in report["skipped_invalid_json"]
    conn.close()


def test_invalid_profile_payload_skipped(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon6.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (6, '6', NULL)")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    invalid = _valid_user_profile(6)
    invalid["notification"]["allowed_housing_types"] = ["castle"]
    _write_profile(profiles_dir / "user_6.json", invalid)

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert "user_6.json" in report["skipped_invalid_profile"]
    conn.close()


def test_missing_subscriber_skipped(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon7.db")
    _init_subscribers(conn)
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_77.json", _valid_user_profile(77))

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert "user_77.json" in report["missing_subscribers"]
    conn.close()


def test_reserved_profiles_ignored(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon8.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (8, '8', NULL)")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "baseline.json", _valid_user_profile(8) | {"profile_id": "baseline"})
    _write_profile(profiles_dir / "default.json", _valid_user_profile(8) | {"profile_id": "default"})

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert report["orphans"] == []
    assert report["skipped_invalid_json"] == []
    assert report["skipped_invalid_profile"] == []
    conn.close()


def test_malformed_filename_ignored_and_reported(tmp_path):
    conn = sqlite3.connect(tmp_path / "recon9.db")
    _init_subscribers(conn)
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (9, '9', NULL)")
    conn.commit()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir / "user_x.json", _valid_user_profile(9))

    report = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    assert "user_x.json" in report["skipped_malformed_name"]
    conn.close()
