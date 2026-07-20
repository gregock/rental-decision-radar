from __future__ import annotations

import json
import sqlite3
import logging
import math
from pathlib import Path

try:
    from config import profiles_dir as resolve_profiles_dir
    from config import subscriber_profiles_path as resolve_subscriber_profiles_path
    from config import db_path as resolve_db_path
except ModuleNotFoundError:
    from scripts.config import profiles_dir as resolve_profiles_dir
    from scripts.config import subscriber_profiles_path as resolve_subscriber_profiles_path
    from scripts.config import db_path as resolve_db_path

PROFILES_DIR = resolve_profiles_dir()
SUBSCRIBER_PROFILE_MAP_PATH = resolve_subscriber_profiles_path()
SUBSCRIBER_DB_PATH = resolve_db_path()
logger = logging.getLogger(__name__)

ALLOWED_HOUSING_TYPES = {"apartment", "room", "house", "townhouse"}
PREFERENCE_MODES = {"any", "required", "avoid"}
PREFERENCE_AMENITIES = {
    "balcony", "dishwasher", "elevator", "parking", "pets_allowed",
    "furnished", "washing_machine", "dryer", "charging_station",
}
FLOOR_BANDS = {"ground", "low", "mid", "high"}


def _validate_number(value, field_name: str, *, min_value: float | None = None) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite")
    if min_value is not None and number < min_value:
        raise ValueError(f"{field_name} must be >= {min_value}")
    return number


def _validate_profile_payload(raw: dict, expected_profile_id: str) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("profile payload must be an object")

    profile_id = str(raw.get("profile_id") or "").strip()
    if not profile_id:
        raise ValueError("profile_id must be a non-empty string")
    if profile_id != expected_profile_id:
        raise ValueError(
            f"profile_id mismatch: expected '{expected_profile_id}', got '{profile_id}'"
        )

    notification = raw.get("notification")
    if not isinstance(notification, dict):
        raise ValueError("notification must be an object")

    allowed_housing_types = notification.get("allowed_housing_types")
    if not isinstance(allowed_housing_types, list) or not allowed_housing_types:
        raise ValueError("notification.allowed_housing_types must be a non-empty list")

    normalized_housing_types = []
    for value in allowed_housing_types:
        housing_type = str(value).strip().lower()
        if not housing_type:
            raise ValueError("notification.allowed_housing_types contains empty value")
        if housing_type not in ALLOWED_HOUSING_TYPES:
            raise ValueError(
                "notification.allowed_housing_types contains unsupported value"
            )
        normalized_housing_types.append(housing_type)

    include_student_only = notification.get("include_student_only")
    if not isinstance(include_student_only, bool):
        raise ValueError("notification.include_student_only must be boolean")

    max_price = _validate_number(notification.get("max_price"), "notification.max_price", min_value=0)
    max_move_in = _validate_number(notification.get("max_move_in"), "notification.max_move_in", min_value=0)
    min_score = _validate_number(notification.get("min_score"), "notification.min_score")
    min_sqm = _validate_number(notification.get("min_sqm"), "notification.min_sqm", min_value=0)

    preferences = raw.get("preferences", {})
    if preferences is None:
        preferences = {}
    if not isinstance(preferences, dict):
        raise ValueError("preferences must be an object")

    areas = preferences.get("areas", {})
    if not isinstance(areas, dict):
        raise ValueError("preferences.areas must be an object")
    include_areas = _normalize_string_list(areas.get("include", []), "preferences.areas.include")
    exclude_areas = _normalize_string_list(areas.get("exclude", []), "preferences.areas.exclude")

    amenities = preferences.get("amenities", {})
    if not isinstance(amenities, dict):
        raise ValueError("preferences.amenities must be an object")
    normalized_amenities = {}
    for key, value in amenities.items():
        if key not in PREFERENCE_AMENITIES:
            raise ValueError(f"preferences.amenities contains unsupported value: {key}")
        mode = str(value).strip().lower()
        if mode not in PREFERENCE_MODES:
            raise ValueError(f"preferences.amenities.{key} must be any, required, or avoid")
        normalized_amenities[key] = mode

    floor = preferences.get("floor", [])
    if isinstance(floor, dict):
        normalized_floor = {
            "min": _optional_number(floor.get("min"), "preferences.floor.min"),
            "max": _optional_number(floor.get("max"), "preferences.floor.max"),
        }
    elif isinstance(floor, list):
        normalized_floor = []
        for value in floor:
            code = str(value).strip().lower()
            if not code:
                continue
            if code not in FLOOR_BANDS:
                raise ValueError(f"preferences.floor contains unsupported value: {code}")
            if code not in normalized_floor:
                normalized_floor.append(code)
    elif floor in (None, ""):
        normalized_floor = []
    else:
        raise ValueError("preferences.floor must be a list or object")
    rooms = preferences.get("rooms", {})
    if not isinstance(rooms, dict):
        raise ValueError("preferences.rooms must be an object")
    normalized_rooms = {
        "min": _optional_number(rooms.get("min"), "preferences.rooms.min"),
        "max": _optional_number(rooms.get("max"), "preferences.rooms.max"),
    }
    availability = str(preferences.get("availability", "any")).strip().lower()
    if availability not in {"any", "asap", "14d", "30d"} and not (
        availability.endswith("d") and availability[:-1].isdigit()
        and 1 <= int(availability[:-1]) <= 365
    ):
        raise ValueError("preferences.availability must be any, asap, 14d, or 30d")
    lease = preferences.get("lease", {})
    if not isinstance(lease, dict):
        raise ValueError("preferences.lease must be an object")
    normalized_lease = {
        "min": _optional_number(lease.get("min"), "preferences.lease.min"),
        "max": _optional_number(lease.get("max"), "preferences.lease.max"),
        "unlimited": bool(lease.get("unlimited", False)),
    }

    return {
        "profile_id": profile_id,
        "notification": {
            "allowed_housing_types": normalized_housing_types,
            "max_price": max_price,
            "max_move_in": max_move_in,
            "min_score": min_score,
            "min_sqm": min_sqm,
            "include_student_only": include_student_only,
        },
        "preferences": {
            "areas": {"include": include_areas, "exclude": exclude_areas},
            "amenities": normalized_amenities,
            "floor": normalized_floor,
            "rooms": normalized_rooms,
            "availability": availability,
            "lease": normalized_lease,
        },
    }


def _normalize_string_list(value, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list")
    normalized = []
    for item in value:
        text = str(item).strip().lower()
        if text and text not in normalized:
            normalized.append(text)
    return normalized


def _optional_number(value, field_name: str):
    if value is None or value == "":
        return None
    return _validate_number(value, field_name, min_value=0)


def load_profile(profile_id: str = "baseline") -> dict:
    """
    Phase 1 loader for notification profiles.

    Compatibility contract:
    - If a non-baseline profile file is missing/invalid/incomplete, we fall back
      to the checked-in baseline profile.
    """
    profile_path = PROFILES_DIR / f"{profile_id}.json"
    if not profile_path.exists():
        if profile_id == "baseline":
            raise ValueError(f"Final fallback profile missing: {profile_path}")
        logger.warning(
            "profile_loader_fallback reason=profile_file_missing requested_profile_id=%s fallback_profile_id=baseline",
            profile_id,
        )
        return load_profile("baseline")

    try:
        raw = json.loads(profile_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        if profile_id == "baseline":
            raise ValueError(f"Final fallback profile has invalid JSON: {profile_path}") from exc
        logger.warning(
            "profile_loader_fallback reason=invalid_profile_json requested_profile_id=%s fallback_profile_id=baseline",
            profile_id,
        )
        return load_profile("baseline")

    try:
        return _validate_profile_payload(raw, profile_id)
    except ValueError as exc:
        if profile_id == "baseline":
            raise ValueError(f"Final fallback profile is invalid: {exc}") from exc
        logger.warning(
            "profile_loader_fallback reason=invalid_profile_payload requested_profile_id=%s fallback_profile_id=baseline error=%s",
            profile_id,
            exc,
        )
        return load_profile("baseline")


def _profile_file_exists(profile_id: str) -> bool:
    return (PROFILES_DIR / f"{profile_id}.json").exists()


def _load_json_profile_mapping() -> tuple[str, dict[str, str]]:
    fallback = "baseline"

    if not SUBSCRIBER_PROFILE_MAP_PATH.exists():
        return fallback, {}

    try:
        raw = json.loads(SUBSCRIBER_PROFILE_MAP_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning(
            "subscriber_profile_map_fallback reason=invalid_mapping_json fallback_profile_id=%s",
            fallback,
        )
        return fallback, {}

    if not isinstance(raw, dict):
        logger.warning(
            "subscriber_profile_map_fallback reason=invalid_mapping_payload fallback_profile_id=%s",
            fallback,
        )
        return fallback, {}

    default_profile_id = fallback
    if "default_profile_id" in raw:
        raw_default = raw.get("default_profile_id")
        if isinstance(raw_default, str) and raw_default.strip():
            default_profile_id = raw_default.strip()
        else:
            logger.warning(
                "subscriber_profile_map_invalid_default reason=default_profile_id_not_nonempty_string fallback_profile_id=%s",
                fallback,
            )

    raw_map = raw.get("subscriber_profiles")
    if not isinstance(raw_map, dict):
        if "subscriber_profiles" in raw:
            logger.warning(
                "subscriber_profile_map_invalid_entries reason=subscriber_profiles_not_object"
            )
        return default_profile_id, {}

    normalized_map: dict[str, str] = {}
    for key, value in raw_map.items():
        subscriber_key = str(key).strip()
        profile_id = str(value).strip()
        if not subscriber_key or not profile_id:
            logger.warning(
                "subscriber_profile_map_skip_invalid_entry reason=empty_key_or_value key=%s",
                key,
            )
            continue
        if not subscriber_key.isdigit():
            logger.warning(
                "subscriber_profile_map_skip_invalid_entry reason=non_numeric_subscriber_id key=%s",
                key,
            )
            continue
        if subscriber_key and profile_id:
            normalized_map[subscriber_key] = profile_id

    return default_profile_id, normalized_map


def _ensure_subscribers_profile_id_column(conn: sqlite3.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscribers'")
    if cursor.fetchone() is None:
        return

    cursor.execute("PRAGMA table_info(subscribers)")
    columns = {row[1] for row in cursor.fetchall()}
    if "profile_id" not in columns:
        cursor.execute("ALTER TABLE subscribers ADD COLUMN profile_id TEXT")
        cursor.execute("PRAGMA table_info(subscribers)")
        columns = {row[1] for row in cursor.fetchall()}

    if "profile_id" in columns:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_subscribers_profile_id ON subscribers(profile_id)"
        )


def _subscriber_columns(conn: sqlite3.Connection) -> set[str]:
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(subscribers)")
    return {row[1] for row in cursor.fetchall()}


def ensure_subscriber_profile_mapping_state() -> None:
    """
    Phase B migration helper (idempotent):
    - Ensure subscribers.profile_id exists.
    - Backfill empty profile_id values from JSON map when available.
    - Ensure subscriber 1 defaults to baseline.
    - Assign default profile to active subscribers still missing a profile.
    """
    db_path = Path(SUBSCRIBER_DB_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    default_profile_id, subscriber_profile_map = _load_json_profile_mapping()
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        _ensure_subscribers_profile_id_column(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscribers'")
        if cursor.fetchone() is None:
            conn.commit()
            return

        columns = _subscriber_columns(conn)
        if "profile_id" not in columns:
            logger.error(
                "subscriber_profile_mapping_schema_error reason=missing_profile_id_column_after_ensure"
            )
            conn.commit()
            return

        try:
            rows = cursor.execute(
                """
                SELECT id, is_active, profile_id
                FROM subscribers
                """
            ).fetchall()
        except sqlite3.OperationalError as exc:
            logger.warning(
                "subscriber_profile_mapping_schema_error reason=query_failed error=%s",
                exc,
            )
            conn.commit()
            return

        for subscriber_id, is_active, profile_id in rows:
            existing = str(profile_id or "").strip()
            if existing:
                continue

            key = str(subscriber_id)
            mapped = subscriber_profile_map.get(key)
            if mapped:
                target = mapped
            elif key == "1":
                target = "baseline"
            elif int(is_active or 0) == 1:
                target = default_profile_id or "baseline"
            else:
                target = ""

            if target:
                cursor.execute(
                    "UPDATE subscribers SET profile_id = ? WHERE id = ?",
                    (target, subscriber_id),
                )

        conn.commit()
    finally:
        conn.close()


def _get_db_profile_id_for_subscriber(subscriber_id: int | str) -> str | None:
    db_path = Path(SUBSCRIBER_DB_PATH)
    if not db_path.exists():
        return None

    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscribers'")
        if cursor.fetchone() is None:
            return None

        cursor.execute("PRAGMA table_info(subscribers)")
        columns = {row[1] for row in cursor.fetchall()}
        if "profile_id" not in columns:
            return None

        row = cursor.execute(
            "SELECT profile_id FROM subscribers WHERE id = ?",
            (int(subscriber_id),),
        ).fetchone()
        if row is None:
            return None

        profile_id = str(row[0] or "").strip()
        return profile_id or None
    except (TypeError, ValueError, sqlite3.OperationalError):
        return None
    finally:
        conn.close()


def get_profile_id_for_subscriber(subscriber_id: int | str) -> str:
    """
    Resolve subscriber -> profile_id mapping.

    Safety contract for current production behavior:
    - Any missing/invalid mapping falls back to "baseline".
    - Unknown mapped profile ids fall back at load time to compatibility behavior,
      and matcher layer resolves to baseline via get_profile_for_subscriber.
    """
    ensure_subscriber_profile_mapping_state()

    fallback = "baseline"

    db_profile_id = _get_db_profile_id_for_subscriber(subscriber_id)
    if db_profile_id and _profile_file_exists(db_profile_id):
        return db_profile_id

    default_profile_id, subscriber_profiles = _load_json_profile_mapping()
    mapped = subscriber_profiles.get(str(subscriber_id).strip())
    if mapped and _profile_file_exists(mapped):
        return mapped

    if _profile_file_exists(default_profile_id):
        return default_profile_id

    return fallback


def get_profile_for_subscriber(subscriber_id: int | str) -> dict:
    profile_id = get_profile_id_for_subscriber(subscriber_id)
    if not _profile_file_exists(profile_id) and profile_id != "baseline":
        return load_profile("baseline")
    return load_profile(profile_id)
