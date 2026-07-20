import sqlite3

from scripts.tools.db_integrity_check import run_integrity_check


def test_integrity_check_ok_for_valid_db(tmp_path):
    db_path = tmp_path / "valid.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO sample (value) VALUES ('x')")

    ok, detail = run_integrity_check(db_path, full=False)

    assert ok is True
    assert detail == "ok"


def test_integrity_check_fails_for_missing_db(tmp_path):
    db_path = tmp_path / "missing.db"

    ok, detail = run_integrity_check(db_path, full=True)

    assert ok is False
    assert "db_missing" in detail
