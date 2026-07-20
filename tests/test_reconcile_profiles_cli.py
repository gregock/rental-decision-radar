import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.tools import reconcile_profiles as cli


def _init_subscribers(db_path: Path):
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
            profile_id TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute("INSERT INTO subscribers (id, contact_endpoint_id, profile_id) VALUES (1, '1', '')")
    conn.commit()
    conn.close()


def _write_profile(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '{"profile_id":"user_1","notification":{"allowed_housing_types":["apartment"],"max_price":12000,"max_move_in":60000,"min_score":0,"min_sqm":20,"include_student_only":false}}',
        encoding="utf-8",
    )


def test_cli_dry_run_does_not_apply(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli_dry.db"
    profiles_dir = tmp_path / "profiles"
    _init_subscribers(db_path)
    _write_profile(profiles_dir / "user_1.json")

    monkeypatch.setattr(sys, "argv", [
        "reconcile_profiles.py",
        "--db-path",
        str(db_path),
        "--profiles-dir",
        str(profiles_dir),
    ])

    code = cli.main()
    out = capsys.readouterr().out

    assert code == 0
    assert "mode=dry-run" in out

    conn = sqlite3.connect(db_path)
    profile_id = conn.execute("SELECT profile_id FROM subscribers WHERE id = 1").fetchone()[0]
    conn.close()
    assert str(profile_id or "") == ""


def test_cli_apply_updates_profile_link(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli_apply.db"
    profiles_dir = tmp_path / "profiles"
    _init_subscribers(db_path)
    _write_profile(profiles_dir / "user_1.json")

    monkeypatch.setattr(sys, "argv", [
        "reconcile_profiles.py",
        "--apply",
        "--db-path",
        str(db_path),
        "--profiles-dir",
        str(profiles_dir),
    ])

    code = cli.main()
    out = capsys.readouterr().out

    assert code == 0
    assert "mode=apply" in out

    conn = sqlite3.connect(db_path)
    profile_id = conn.execute("SELECT profile_id FROM subscribers WHERE id = 1").fetchone()[0]
    conn.close()
    assert profile_id == "user_1"
