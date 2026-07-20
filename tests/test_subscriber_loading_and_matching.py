import sqlite3
import logging
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import subscriber_matcher
from scripts import profile_config


def _init_subscribers_table(db_path: Path, with_profile_id: bool = True):
    conn = sqlite3.connect(db_path)
    profile_col = ", profile_id TEXT" if with_profile_id else ""
    conn.execute(
        f"""
        CREATE TABLE subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_endpoint_id TEXT UNIQUE,
            contact_handle TEXT,
            display_name TEXT,
            tier TEXT NOT NULL DEFAULT 'free',
            is_active INTEGER NOT NULL DEFAULT 1
            {profile_col}
        )
        """
    )
    conn.commit()
    conn.close()


def _init_listings_table(db_path: Path):
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE listings (
            case_number TEXT,
            status TEXT,
            url TEXT,
            housing_type TEXT,
            total_monthly INTEGER,
            sqm INTEGER,
            move_in_price INTEGER,
            student_only INTEGER,
            score INTEGER,
            created_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def test_load_active_subscribers_reads_from_db_and_ignores_inactive(tmp_path, monkeypatch):
    db_path = tmp_path / "subs.db"
    _init_subscribers_table(db_path, with_profile_id=True)

    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (1, '111', 'u1', 'User 1', 'free', 1, 'baseline')"
    )
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (2, '222', 'u2', 'User 2', 'free', 0, 'default')"
    )
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (3, '333', 'u3', 'User 3', 'premium', 1, 'default')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)

    subscribers = subscriber_matcher.load_active_subscribers()

    ids = [s["id"] for s in subscribers]
    assert ids == [1, 3]
    assert subscribers[0]["profile_id"] == "baseline"
    assert subscribers[1]["profile_id"] == "default"


def test_load_active_subscribers_falls_back_when_table_missing(tmp_path, monkeypatch):
    db_path = tmp_path / "empty.db"
    sqlite3.connect(db_path).close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "999")

    subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert subscribers[0]["id"] == 1
    assert subscribers[0]["contact_endpoint_id"] == "999"
    assert subscribers[0]["profile_id"] == "baseline"


def test_missing_db_logs_fallback_reason(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "does_not_exist.db"
    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "999")

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert "subscriber_loader_fallback reason=db_missing" in caplog.text


def test_load_active_subscribers_falls_back_when_no_active_rows(tmp_path, monkeypatch):
    db_path = tmp_path / "subs_no_active.db"
    _init_subscribers_table(db_path, with_profile_id=False)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active) VALUES (1, '111', 'u1', 'User 1', 'free', 0)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "888")

    subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert subscribers[0]["id"] == 1
    assert subscribers[0]["contact_endpoint_id"] == "888"


def test_no_active_subscribers_logs_fallback_reason(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "subs_no_active_log.db"
    _init_subscribers_table(db_path, with_profile_id=False)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active) VALUES (1, '111', 'u1', 'User 1', 'free', 0)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "777")

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert "subscriber_loader_fallback reason=no_active_subscribers" in caplog.text


def test_missing_subscribers_table_logs_fallback_reason(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "table_missing.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE something_else (id INTEGER)")
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "666")

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert "subscriber_loader_fallback reason=table_missing" in caplog.text


def test_db_error_logs_fallback_reason(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "db_error.db"
    _init_subscribers_table(db_path, with_profile_id=True)

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "555")

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(subscriber_matcher.sqlite3, "connect", _boom)

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert "subscriber_loader_fallback reason=db_error" in caplog.text


def test_empty_contact_endpoint_id_row_is_skipped_and_logged(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "skip_invalid_row.db"
    _init_subscribers_table(db_path, with_profile_id=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (1, '', 'u1', 'User 1', 'free', 1, 'baseline')"
    )
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (2, '222', 'u2', 'User 2', 'free', 1, 'default')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert [s["id"] for s in subscribers] == [2]
    assert "subscriber_loader_skip_invalid reason=missing_contact_endpoint_id subscriber_id=1" in caplog.text


def test_all_invalid_active_rows_fall_back_to_legacy_env(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "all_invalid_rows.db"
    _init_subscribers_table(db_path, with_profile_id=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (1, '', 'u1', 'User 1', 'free', 1, 'baseline')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "444")

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert len(subscribers) == 1
    assert subscribers[0]["id"] == 1
    assert subscribers[0]["contact_endpoint_id"] == "444"
    assert "subscriber_loader_fallback reason=all_active_rows_invalid" in caplog.text


def test_valid_rows_do_not_trigger_fallback_warning(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "valid_rows_no_fallback.db"
    _init_subscribers_table(db_path, with_profile_id=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active, profile_id) VALUES (1, '111', 'u1', 'User 1', 'free', 1, 'baseline')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", db_path)

    with caplog.at_level(logging.WARNING):
        subscribers = subscriber_matcher.load_active_subscribers()

    assert [s["id"] for s in subscribers] == [1]
    assert "subscriber_loader_fallback" not in caplog.text


def test_subscriber_specific_profiles_are_respected_in_matching(tmp_path, monkeypatch):
    listings_db = tmp_path / "listings.db"
    _init_listings_table(listings_db)

    conn = sqlite3.connect(listings_db)
    conn.execute(
        """
        INSERT INTO listings (case_number, status, url, housing_type, total_monthly, sqm, move_in_price, student_only, score, created_at)
        VALUES ('c1', 'new', 'https://example.com/id-1', 'room', 8000, 25, 30000, 0, 30, '2026-01-01')
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "DB_PATH", str(listings_db))

    def _profile_for_subscriber(subscriber_id):
        if int(subscriber_id) == 2:
            return {
                "profile_id": "room_only",
                "notification": {
                    "allowed_housing_types": ["room"],
                    "max_price": 20000,
                    "max_move_in": 60000,
                    "min_score": 0,
                    "min_sqm": 0,
                    "include_student_only": True,
                },
            }
        return {
            "profile_id": "baseline",
            "notification": {
                "allowed_housing_types": ["apartment"],
                "max_price": 20000,
                "max_move_in": 60000,
                "min_score": 0,
                "min_sqm": 0,
                "include_student_only": True,
            },
        }

    monkeypatch.setattr(subscriber_matcher, "get_profile_for_subscriber", _profile_for_subscriber)

    sub1_matches = subscriber_matcher.select_matches_for_subscriber({"id": 1})
    sub2_matches = subscriber_matcher.select_matches_for_subscriber({"id": 2})

    assert len(sub1_matches) == 0
    assert len(sub2_matches) == 1


def test_select_matches_default_db_path_honors_housing_db_path(tmp_path, monkeypatch):
    db_path = tmp_path / "env_default.db"
    _init_listings_table(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO listings (case_number, status, url, housing_type, total_monthly, sqm, move_in_price, student_only, score, created_at)
        VALUES ('c-env', 'new', 'https://example.com/id-env', 'apartment', 9000, 40, 20000, 0, 55, '2026-01-01')
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("HOUSING_DB_PATH", str(db_path))
    monkeypatch.setattr(subscriber_matcher, "DB_PATH", None)
    monkeypatch.setattr(
        subscriber_matcher,
        "get_profile_for_subscriber",
        lambda _sid: {
            "profile_id": "baseline",
            "notification": {
                "allowed_housing_types": ["apartment"],
                "max_price": 20000,
                "max_move_in": 60000,
                "min_score": 0,
                "min_sqm": 0,
                "include_student_only": True,
            },
        },
    )

    matches = subscriber_matcher.select_matches_for_subscriber({"id": 1})
    assert len(matches) == 1
    assert matches[0]["case_number"] == "c-env"


def test_select_matches_explicit_db_path_wins_over_env_default(tmp_path, monkeypatch):
    env_db = tmp_path / "env.db"
    explicit_db = tmp_path / "explicit.db"
    _init_listings_table(env_db)
    _init_listings_table(explicit_db)

    conn = sqlite3.connect(env_db)
    conn.execute(
        """
        INSERT INTO listings (case_number, status, url, housing_type, total_monthly, sqm, move_in_price, student_only, score, created_at)
        VALUES ('c-env', 'new', 'https://example.com/id-env', 'apartment', 9000, 40, 20000, 0, 55, '2026-01-01')
        """
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(explicit_db)
    conn.execute(
        """
        INSERT INTO listings (case_number, status, url, housing_type, total_monthly, sqm, move_in_price, student_only, score, created_at)
        VALUES ('c-explicit', 'new', 'https://example.com/id-explicit', 'room', 7000, 20, 15000, 0, 40, '2026-01-01')
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("HOUSING_DB_PATH", str(env_db))
    monkeypatch.setattr(subscriber_matcher, "DB_PATH", None)
    monkeypatch.setattr(
        subscriber_matcher,
        "get_profile_for_subscriber",
        lambda _sid: {
            "profile_id": "room_only",
            "notification": {
                "allowed_housing_types": ["room"],
                "max_price": 20000,
                "max_move_in": 60000,
                "min_score": 0,
                "min_sqm": 0,
                "include_student_only": True,
            },
        },
    )

    matches = subscriber_matcher.select_matches_for_subscriber({"id": 1}, db_path=explicit_db)
    assert len(matches) == 1
    assert matches[0]["case_number"] == "c-explicit"


def test_select_matches_migrates_legacy_subscribers_profile_id_before_lookup(tmp_path, monkeypatch):
    listings_db = tmp_path / "legacy_profile_id_lookup.db"
    _init_listings_table(listings_db)
    _init_subscribers_table(listings_db, with_profile_id=False)

    conn = sqlite3.connect(listings_db)
    conn.execute(
        "INSERT INTO subscribers (id, contact_endpoint_id, contact_handle, display_name, tier, is_active) VALUES (1, '111', 'u1', 'User 1', 'free', 1)"
    )
    conn.execute(
        """
        INSERT INTO listings (case_number, status, url, housing_type, total_monthly, sqm, move_in_price, student_only, score, created_at)
        VALUES ('c1', 'new', 'https://example.com/id-legacy', 'apartment', 10000, 45, 30000, 0, 20, '2026-01-01')
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(subscriber_matcher, "SUBSCRIBER_DB_PATH", listings_db)
    monkeypatch.setattr(subscriber_matcher, "DB_PATH", str(listings_db))
    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", listings_db)

    subscribers = subscriber_matcher.load_active_subscribers()
    matches = subscriber_matcher.select_matches_for_subscriber(subscribers[0], db_path=listings_db)

    # Legacy listings must not be backfilled when the subscriber window is initialized.
    assert matches == []
