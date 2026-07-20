from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


DEFAULT_DB_PATH = Path("data/listings.db")


def run_integrity_check(db_path: Path, *, full: bool = False) -> tuple[bool, str]:
    if not db_path.exists():
        return False, f"db_missing path={db_path}"

    pragma = "PRAGMA integrity_check;" if full else "PRAGMA quick_check;"

    try:
        with sqlite3.connect(db_path, timeout=30.0) as conn:
            rows = conn.execute(pragma).fetchall()
    except sqlite3.Error as exc:
        return False, f"db_error error={exc}"

    messages = [str(row[0]).strip() for row in rows if row and row[0] is not None]
    if messages == ["ok"]:
        return True, "ok"

    detail = " | ".join(messages) if messages else "unknown_integrity_failure"
    return False, detail


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check SQLite DB integrity for Rental Decision Radar."
    )
    parser.add_argument(
        "--db-path",
        default=str(DEFAULT_DB_PATH),
        help="SQLite database path (default: data/listings.db).",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run PRAGMA integrity_check (slower) instead of quick_check.",
    )
    args = parser.parse_args()

    db_path = Path(args.db_path)
    ok, detail = run_integrity_check(db_path, full=args.full)

    mode = "integrity_check" if args.full else "quick_check"
    if ok:
        print(f"db_integrity status=ok mode={mode} path={db_path}")
        return 0

    print(f"db_integrity status=failed mode={mode} path={db_path} detail={detail}")
    print("recovery_hint: sqlite3 data/listings.db '.recover' > /tmp/listings.recovered.sql")
    print("recovery_hint: sqlite3 /tmp/listings.recovered.db < /tmp/listings.recovered.sql")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
