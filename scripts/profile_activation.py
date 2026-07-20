from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.onboarding_state import get_onboarding_state
from scripts.profile_config import _validate_profile_payload


def _atomic_write_profile_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_path)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def activate_completed_onboarding_profile(
    conn: sqlite3.Connection,
    subscriber_id: int,
    profiles_dir: Path = Path("data/profiles"),
) -> dict:
    state = get_onboarding_state(conn, subscriber_id)
    if state.get("state") != "completed":
        return {
            "success": False,
            "profile_id": None,
            "reason": "onboarding_not_completed",
            "message": "Onboarding is not completed yet.",
        }

    try:
        answers = json.loads(state.get("answers_json") or "{}")
    except json.JSONDecodeError:
        answers = {}

    if not isinstance(answers, dict):
        answers = {}

    final_profile = answers.get("final_profile")
    if not isinstance(final_profile, dict):
        return {
            "success": False,
            "profile_id": None,
            "reason": "final_profile_missing",
            "message": "Completed onboarding state is missing final_profile.",
        }

    expected_profile_id = f"user_{subscriber_id}"
    profile_id = str(final_profile.get("profile_id") or "").strip()

    if profile_id in {"baseline", "default"}:
        return {
            "success": False,
            "profile_id": profile_id or None,
            "reason": "reserved_profile_id",
            "message": "Activation cannot overwrite reserved profiles.",
        }

    if profile_id != expected_profile_id:
        return {
            "success": False,
            "profile_id": profile_id or None,
            "reason": "profile_id_mismatch",
            "message": f"final_profile.profile_id must be {expected_profile_id}.",
        }

    try:
        validated = _validate_profile_payload(final_profile, expected_profile_id)
    except ValueError as exc:
        return {
            "success": False,
            "profile_id": profile_id,
            "reason": "validation_failed",
            "message": f"Profile validation failed: {exc}",
        }

    profile_path = profiles_dir / f"{profile_id}.json"
    try:
        _atomic_write_profile_json(profile_path, validated)
    except Exception as exc:
        return {
            "success": False,
            "profile_id": profile_id,
            "reason": "file_write_failed",
            "message": f"Profile file write failed: {exc}",
        }

    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(subscribers)").fetchall()}
        if "notification_started_at" not in columns:
            conn.execute("ALTER TABLE subscribers ADD COLUMN notification_started_at TEXT")
        conn.execute(
            """
            UPDATE subscribers
            SET profile_id = ?, is_active = 1, notification_started_at = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (profile_id, datetime.now(timezone.utc).isoformat(), subscriber_id),
        )
    except Exception as exc:
        return {
            "success": False,
            "profile_id": profile_id,
            "reason": "db_update_failed",
            "message": f"Subscriber profile update failed: {exc}",
        }

    return {
        "success": True,
        "profile_id": profile_id,
        "reason": "activated",
        "message": f"Profile {profile_id} activated.",
    }


USER_PROFILE_RE = re.compile(r"^user_(\d+)\.json$")


def _iter_user_profile_files(profiles_dir: Path) -> tuple[list[Path], list[Path]]:
    user_files: list[Path] = []
    skipped_malformed_name: list[Path] = []

    if not profiles_dir.exists():
        return user_files, skipped_malformed_name

    for path in sorted(profiles_dir.glob("*.json")):
        name = path.name
        if name in {"baseline.json", "default.json"}:
            continue
        if USER_PROFILE_RE.match(name):
            user_files.append(path)
            continue
        skipped_malformed_name.append(path)

    return user_files, skipped_malformed_name


def _empty_profile_id(value: Any) -> bool:
    return str(value or "").strip() == ""


def find_orphaned_user_profiles(
    conn: sqlite3.Connection,
    profiles_dir: Path = Path("data/profiles"),
) -> dict:
    report = {
        "orphans": [],
        "already_linked": [],
        "conflicts": [],
        "missing_subscribers": [],
        "skipped_invalid_json": [],
        "skipped_invalid_profile": [],
        "skipped_malformed_name": [],
    }

    user_files, malformed = _iter_user_profile_files(profiles_dir)
    report["skipped_malformed_name"] = [p.name for p in malformed]

    conn.row_factory = sqlite3.Row
    for path in user_files:
        match = USER_PROFILE_RE.match(path.name)
        if not match:
            report["skipped_malformed_name"].append(path.name)
            continue

        subscriber_id = int(match.group(1))
        expected_profile_id = f"user_{subscriber_id}"

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report["skipped_invalid_json"].append(path.name)
            continue

        try:
            validated = _validate_profile_payload(payload, expected_profile_id)
        except ValueError:
            report["skipped_invalid_profile"].append(path.name)
            continue

        row = conn.execute(
            "SELECT id, profile_id FROM subscribers WHERE id = ?",
            (subscriber_id,),
        ).fetchone()
        if row is None:
            report["missing_subscribers"].append(path.name)
            continue

        current_profile_id = str(row["profile_id"] or "").strip()
        if current_profile_id == expected_profile_id:
            report["already_linked"].append(path.name)
            continue

        if _empty_profile_id(current_profile_id):
            report["orphans"].append(
                {
                    "subscriber_id": subscriber_id,
                    "profile_id": expected_profile_id,
                    "file": path.name,
                    "current_profile_id": current_profile_id,
                    "validated_profile": validated,
                }
            )
            continue

        report["conflicts"].append(
            {
                "subscriber_id": subscriber_id,
                "file": path.name,
                "expected_profile_id": expected_profile_id,
                "current_profile_id": current_profile_id,
            }
        )

    return report


def reconcile_user_profiles(
    conn: sqlite3.Connection,
    profiles_dir: Path = Path("data/profiles"),
    dry_run: bool = True,
) -> dict:
    findings = find_orphaned_user_profiles(conn, profiles_dir=profiles_dir)

    report = {
        "dry_run": dry_run,
        "orphans_found": len(findings["orphans"]),
        "would_update": len(findings["orphans"]),
        "updated": 0,
        "already_linked": len(findings["already_linked"]),
        "conflicts": findings["conflicts"],
        "missing_subscribers": findings["missing_subscribers"],
        "skipped_invalid_json": findings["skipped_invalid_json"],
        "skipped_invalid_profile": findings["skipped_invalid_profile"],
        "skipped_malformed_name": findings["skipped_malformed_name"],
        "orphans": [
            {
                "subscriber_id": orphan["subscriber_id"],
                "profile_id": orphan["profile_id"],
                "file": orphan["file"],
                "current_profile_id": orphan["current_profile_id"],
            }
            for orphan in findings["orphans"]
        ],
    }

    if dry_run:
        return report

    for orphan in findings["orphans"]:
        conn.execute(
            "UPDATE subscribers SET profile_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (orphan["profile_id"], orphan["subscriber_id"]),
        )
        report["updated"] += 1

    report["would_update"] = report["updated"]
    return report
