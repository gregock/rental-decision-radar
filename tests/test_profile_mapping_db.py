import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import profile_config


def _write_profile(profiles_dir: Path, profile_id: str):
    profiles_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "profile_id": profile_id,
        "notification": {
            "allowed_housing_types": ["apartment"],
            "max_price": 12000,
            "max_move_in": 60000,
            "min_score": 10,
            "min_sqm": 20,
            "include_student_only": False,
        },
    }
    (profiles_dir / f"{profile_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def _init_subscribers_without_profile_id(db_path: Path):
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_endpoint_id TEXT UNIQUE,
            contact_handle TEXT,
            display_name TEXT,
            tier TEXT NOT NULL DEFAULT 'free',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def _subscriber_columns(db_path: Path) -> set[str]:
    conn = sqlite3.connect(db_path)
    rows = conn.execute("PRAGMA table_info(subscribers)").fetchall()
    conn.close()
    return {row[1] for row in rows}


def test_migration_adds_profile_id_to_existing_subscribers_table(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_add_column.db"
    _init_subscribers_without_profile_id(db_path)

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {}}), encoding="utf-8")

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile_config.ensure_subscriber_profile_mapping_state()

    assert "profile_id" in _subscriber_columns(db_path)


def test_migration_is_idempotent(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_idempotent.db"
    _init_subscribers_without_profile_id(db_path)

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {}}), encoding="utf-8")

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile_config.ensure_subscriber_profile_mapping_state()
    profile_config.ensure_subscriber_profile_mapping_state()

    assert "profile_id" in _subscriber_columns(db_path)


def test_subscriber_1_backfills_to_default_profile(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_backfill.db"
    _init_subscribers_without_profile_id(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, is_active) VALUES (1, '1001', 'sample_user', 'Sample User', 1)"
    )
    conn.commit()
    conn.close()

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(json.dumps({"default_profile_id": "default", "subscriber_profiles": {}}), encoding="utf-8")

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile_config.ensure_subscriber_profile_mapping_state()

    conn = sqlite3.connect(db_path)
    value = conn.execute("SELECT profile_id FROM subscribers WHERE id = 1").fetchone()[0]
    conn.close()
    assert value == "baseline"


def test_db_profile_id_overrides_json_mapping(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_db_overrides_json.db"
    _init_subscribers_without_profile_id(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("ALTER TABLE subscribers ADD COLUMN profile_id TEXT")
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, is_active, profile_id) VALUES (2, '2', 'u2', 'U2', 1, 'default')"
    )
    conn.commit()
    conn.close()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline")
    _write_profile(profiles_dir, "default")

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {"2": "baseline"}}),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    assert profile_config.get_profile_id_for_subscriber(2) == "default"


def test_missing_db_profile_id_falls_back_to_json(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_json_fallback.db"
    _init_subscribers_without_profile_id(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("ALTER TABLE subscribers ADD COLUMN profile_id TEXT")
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, is_active, profile_id) VALUES (3, '3', 'u3', 'U3', 1, '')"
    )
    conn.commit()
    conn.close()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline")
    _write_profile(profiles_dir, "default")

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {"3": "default"}}),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    assert profile_config.get_profile_id_for_subscriber(3) == "default"


def test_missing_db_and_json_falls_back_to_baseline(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_baseline_fallback.db"

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline")

    map_path = tmp_path / "missing_subscriber_profiles.json"

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    assert profile_config.get_profile_id_for_subscriber(99) == "baseline"


def test_invalid_db_profile_id_falls_back_to_baseline(tmp_path, monkeypatch):
    db_path = tmp_path / "phase_b_invalid_db_profile.db"
    _init_subscribers_without_profile_id(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("ALTER TABLE subscribers ADD COLUMN profile_id TEXT")
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, is_active, profile_id) VALUES (4, '4', 'u4', 'U4', 1, 'does_not_exist')"
    )
    conn.commit()
    conn.close()

    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline")

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {}}), encoding="utf-8")

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    assert profile_config.get_profile_id_for_subscriber(4) == "baseline"


def test_mapping_state_never_selects_profile_id_when_column_missing(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "phase_b_no_profile_id_select.db"
    _init_subscribers_without_profile_id(db_path)

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(json.dumps({"default_profile_id": "baseline", "subscriber_profiles": {}}), encoding="utf-8")

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    original_ensure = profile_config._ensure_subscribers_profile_id_column

    def broken_ensure(conn):
        # Simulates a legacy/broken migration path that does not add the column.
        return None

    monkeypatch.setattr(profile_config, "_ensure_subscribers_profile_id_column", broken_ensure)

    with caplog.at_level("ERROR"):
        profile_config.ensure_subscriber_profile_mapping_state()

    assert "missing_profile_id_column_after_ensure" in caplog.text
    assert "profile_id" not in _subscriber_columns(db_path)

    # Sanity check that the real helper still repairs schema idempotently.
    monkeypatch.setattr(profile_config, "_ensure_subscribers_profile_id_column", original_ensure)
    profile_config.ensure_subscriber_profile_mapping_state()
    assert "profile_id" in _subscriber_columns(db_path)
