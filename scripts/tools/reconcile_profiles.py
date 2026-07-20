from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from scripts.db import DB_PATH
from scripts.profile_activation import reconcile_user_profiles


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reconcile orphaned user_<id>.json profiles with subscribers.profile_id")
    parser.add_argument("--apply", action="store_true", help="Apply DB updates. Default is dry-run.")
    parser.add_argument("--profiles-dir", default="data/profiles", help="Profiles directory path.")
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite DB path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dry_run = not args.apply
    db_path = Path(args.db_path)
    profiles_dir = Path(args.profiles_dir)

    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        report = reconcile_user_profiles(conn, profiles_dir=profiles_dir, dry_run=dry_run)
        if args.apply:
            conn.commit()
        else:
            conn.rollback()
    finally:
        conn.close()

    print(f"mode={'dry-run' if dry_run else 'apply'}")
    print(f"orphans_found={report['orphans_found']}")
    print(f"would_update={report['would_update']}")
    print(f"updated={report['updated']}")
    print(f"already_linked={report['already_linked']}")
    print(f"conflicts={len(report['conflicts'])}")
    print(f"missing_subscribers={len(report['missing_subscribers'])}")
    print(f"skipped_invalid_json={len(report['skipped_invalid_json'])}")
    print(f"skipped_invalid_profile={len(report['skipped_invalid_profile'])}")
    print(f"skipped_malformed_name={len(report['skipped_malformed_name'])}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
