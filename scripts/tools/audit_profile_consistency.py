from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any

from scripts.db import DB_PATH
from scripts.onboarding_state import ensure_onboarding_schema
from scripts.profile_config import _validate_profile_payload


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _format_profile_summary(profile: dict[str, Any]) -> str:
    notification = profile.get("notification") or {}
    prefs = profile.get("preferences") or {}
    return (
        f"housing={notification.get('allowed_housing_types')} "
        f"price={notification.get('max_price')} "
        f"sqm={notification.get('min_sqm')} "
        f"availability={prefs.get('availability')} "
        f"amenities={prefs.get('amenities')} "
        f"rooms={prefs.get('rooms')} "
        f"floor={prefs.get('floor')}"
    )


def _subscriber_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT id, profile_id, contact_endpoint_id, display_name, is_active, notification_started_at
        FROM subscribers
        ORDER BY id ASC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _onboarding_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT subscriber_id, state, answers_json, completed_at
        FROM subscriber_onboarding_state
        ORDER BY subscriber_id ASC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit profile/filter consistency across DB, onboarding and profile files"
    )
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite DB path.")
    parser.add_argument("--profiles-dir", default="profiles", help="Profiles directory path.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Rewrite profile files from completed onboarding state when drift is found.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    db_path = Path(args.db_path)
    profiles_dir = Path(args.profiles_dir)

    if not db_path.exists():
        print(f"db_missing|{db_path}")
        return 1

    issues: list[str] = []
    fixes = 0
    profile_summaries: list[str] = []

    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        ensure_onboarding_schema(conn)
        public_profiles = sorted(profiles_dir.glob("*.json"))
        if not public_profiles:
            issues.append(f"profiles_dir_empty|{profiles_dir}")
        for profile_path in public_profiles:
            profile_id = profile_path.stem
            try:
                file_profile = _validate_profile_payload(_load_json(profile_path), profile_id)
            except Exception as exc:
                issues.append(
                    f"profile={profile_id}|invalid_profile_file|{type(exc).__name__}:{exc}"
                )
                continue
            profile_summaries.append(
                f"profile={profile_id}|{_format_profile_summary(file_profile)}"
            )

        subscribers_available = _table_exists(conn, "subscribers")
        print(
            "subscribers="
            + ("available" if subscribers_available else "skipped|missing_subscribers_table")
        )
        if subscribers_available:
            subscribers = _subscriber_rows(conn)
            onboarding = {row["subscriber_id"]: row for row in _onboarding_rows(conn)}

            for subscriber in subscribers:
                subscriber_id = int(subscriber["id"])
                profile_id = str(subscriber.get("profile_id") or "").strip()

                if not profile_id:
                    issues.append(f"subscriber={subscriber_id}|missing_profile_id")
                    continue

                profile_path = profiles_dir / f"{profile_id}.json"
                if not profile_path.exists():
                    issues.append(f"subscriber={subscriber_id}|missing_profile_file|profile_id={profile_id}")
                    continue

                try:
                    file_profile = _validate_profile_payload(_load_json(profile_path), profile_id)
                except Exception as exc:
                    issues.append(
                        f"subscriber={subscriber_id}|invalid_profile_file|profile_id={profile_id}|{type(exc).__name__}:{exc}"
                    )
                    continue

                onboarding_row = onboarding.get(subscriber_id)
                if onboarding_row and str(onboarding_row.get("state") or "") == "completed":
                    try:
                        answers = json.loads(str(onboarding_row.get("answers_json") or "{}"))
                    except json.JSONDecodeError:
                        issues.append(f"subscriber={subscriber_id}|invalid_onboarding_answers_json")
                        continue

                    final_profile = answers.get("final_profile")
                    if isinstance(final_profile, dict):
                        try:
                            normalized_final = _validate_profile_payload(final_profile, profile_id)
                            if normalized_final != file_profile:
                                issues.append(
                                    f"subscriber={subscriber_id}|onboarding_file_mismatch|profile_id={profile_id}"
                                )
                                if args.apply:
                                    profile_path.write_text(
                                        json.dumps(normalized_final, indent=2, ensure_ascii=False),
                                        encoding="utf-8",
                                    )
                                    fixes += 1
                        except Exception as exc:
                            issues.append(
                                f"subscriber={subscriber_id}|invalid_final_profile|{type(exc).__name__}:{exc}"
                            )
                    else:
                        issues.append(f"subscriber={subscriber_id}|missing_final_profile")

                print(
                    f"subscriber={subscriber_id}|profile_id={profile_id}|active={subscriber.get('is_active')}|"
                    f"{_format_profile_summary(file_profile)}"
                )

        for summary in profile_summaries:
            print(summary)

        if issues:
            print("issues=")
            for issue in issues:
                print(issue)
        else:
            print("issues=none")

        if fixes:
            print(f"fixed={fixes}")
            conn.commit()

        return 0 if not issues else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
