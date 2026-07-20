from __future__ import annotations

import os
import sqlite3
import logging
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from profile_config import get_profile_for_subscriber
    from db import DB_PATH as SUBSCRIBER_DB_PATH
    from config import db_path as resolve_config_db_path
    from price_baseline import load_price_baselines, market_value_signal
except ModuleNotFoundError:
    from scripts.profile_config import get_profile_for_subscriber
    from scripts.db import DB_PATH as SUBSCRIBER_DB_PATH
    from scripts.config import db_path as resolve_config_db_path
    from scripts.price_baseline import load_price_baselines, market_value_signal

# Compatibility override hook for tests/callers that monkeypatch module-level path.
# When empty/None, resolver falls back to central config.
DB_PATH = None
logger = logging.getLogger(__name__)

MONTH_NAMES = {
    "januar": 1, "februar": 2, "marts": 3, "april": 4, "maj": 5,
    "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10,
    "november": 11, "december": 12,
}

MAX_SOURCE_AGE_MINUTES = 48 * 60
FLOOR_BANDS = {"ground", "low", "mid", "high"}


def _load_market_baseline_index(db_path: Path) -> dict[tuple[str, str], dict]:
    try:
        baselines = load_price_baselines(db_path)
    except (OSError, sqlite3.Error) as exc:
        logger.warning("market_baseline_unavailable db_path=%s error=%s", db_path, exc)
        return {}
    return {(row["area"], row["sqm_bucket"]): row for row in baselines}


def _legacy_env_subscriber() -> dict:
    return {
        "id": 1,
        "contact_endpoint_id": str(os.environ.get("CONTACT_ENDPOINT_ID") or "").strip(),
        "display_name": "Primary Subscriber",
        "contact_handle": "primary",
        "tier": "free",
        "is_active": 1,
        "profile_id": "baseline",
    }


def _fallback_subscribers(reason: str) -> list[dict]:
    logger.warning("subscriber_loader_fallback reason=%s", reason)
    return [_legacy_env_subscriber()]


def _record_rejection(
    reason: str,
    listing: dict,
    *,
    stats: dict[str, int] | None = None,
    details: str = "",
) -> bool:
    if stats is not None:
        stats[reason] = stats.get(reason, 0) + 1

    case_number = listing.get("case_number")
    if details:
        logger.debug(
            "subscriber_matcher_skip reason=%s case_number=%s %s",
            reason,
            case_number,
            details,
        )
    else:
        logger.debug(
            "subscriber_matcher_skip reason=%s case_number=%s",
            reason,
            case_number,
        )
    return False


def _floor_band_from_number(floor_number: float) -> str:
    if floor_number <= 0:
        return "ground"
    if floor_number <= 3:
        return "low"
    if floor_number <= 6:
        return "mid"
    return "high"


def _normalize_floor_preferences(raw_floor) -> tuple[str, set[str] | None, float | None, float | None]:
    """
    Normalize legacy numeric ranges and current band selections.

    Returns:
    - ("range", None, min_value, max_value) for dict payloads
    - ("bands", selected_bands, None, None) for list payloads
    - ("any", None, None, None) when the filter is absent or empty
    """
    if isinstance(raw_floor, dict):
        min_value = _to_float_or_none(raw_floor.get("min"))
        max_value = _to_float_or_none(raw_floor.get("max"))
        if min_value is None and max_value is None:
            return "any", None, None, None
        return "range", None, min_value, max_value

    if isinstance(raw_floor, list):
        selected: set[str] = set()
        for value in raw_floor:
            code = _normalize_text(value)
            if code in FLOOR_BANDS:
                selected.add(code)
        if selected:
            return "bands", selected, None, None

    return "any", None, None, None

def load_active_subscribers():
    db_path = Path(SUBSCRIBER_DB_PATH)
    if not db_path.exists():
        return _fallback_subscribers("db_missing")

    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscribers'")
        if cursor.fetchone() is None:
            conn.close()
            return _fallback_subscribers("table_missing")

        cursor.execute("PRAGMA table_info(subscribers)")
        columns = {row[1] for row in cursor.fetchall()}
        required_columns = {"id", "contact_endpoint_id", "is_active"}
        if not required_columns.issubset(columns):
            conn.close()
            return _fallback_subscribers("schema_missing_required_columns")
        has_profile_id = "profile_id" in columns

        select_cols = [
            "id",
            "contact_endpoint_id",
            "contact_handle",
            "display_name",
            "tier",
            "is_active",
        ]
        if has_profile_id:
            select_cols.append("profile_id")
        if "signup_source" in columns:
            select_cols.append("signup_source")
        if "notification_started_at" not in columns:
            cursor.execute("ALTER TABLE subscribers ADD COLUMN notification_started_at TEXT")
            columns.add("notification_started_at")
        cursor.execute(
            "UPDATE subscribers SET notification_started_at = CURRENT_TIMESTAMP "
            "WHERE is_active = 1 AND notification_started_at IS NULL"
        )
        select_cols.append("notification_started_at")
        conn.commit()

        rows = cursor.execute(
            f"SELECT {', '.join(select_cols)} FROM subscribers WHERE is_active = 1 ORDER BY id ASC"
        ).fetchall()
        conn.close()

        if not rows:
            return _fallback_subscribers("no_active_subscribers")

        subscribers: list[dict] = []
        for row in rows:
            subscriber = dict(row)
            subscriber["id"] = int(subscriber.get("id") or 0)
            subscriber["contact_endpoint_id"] = str(subscriber.get("contact_endpoint_id") or "").strip()
            subscriber["contact_handle"] = str(subscriber.get("contact_handle") or "").strip()
            subscriber["display_name"] = str(subscriber.get("display_name") or "").strip()
            subscriber["tier"] = str(subscriber.get("tier") or "free").strip() or "free"
            subscriber["is_active"] = int(subscriber.get("is_active") or 0)
            if "profile_id" not in subscriber:
                subscriber["profile_id"] = None
            if "signup_source" not in subscriber:
                subscriber["signup_source"] = None
            if "notification_started_at" not in subscriber:
                subscriber["notification_started_at"] = None
            if not subscriber["contact_endpoint_id"]:
                logger.warning(
                    "subscriber_loader_skip_invalid reason=missing_contact_endpoint_id subscriber_id=%s",
                    subscriber["id"],
                )
                continue
            subscribers.append(subscriber)

        if not subscribers:
            return _fallback_subscribers("all_active_rows_invalid")

        return subscribers
    except Exception:
        return _fallback_subscribers("db_error")

def _resolve_matcher_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    if DB_PATH:
        return Path(DB_PATH)
    return resolve_config_db_path()


def select_matches_for_subscriber(
    subscriber: dict,
    db_path: str | Path | None = None,
    rejection_stats: dict[str, int] | None = None,
):
    resolved_db_path = _resolve_matcher_db_path(db_path)
    conn = sqlite3.connect(resolved_db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT *
        FROM listings
        ORDER BY score DESC, created_at DESC
        """
    ).fetchall()
    conn.close()
    market_baselines = _load_market_baseline_index(resolved_db_path)

    try:
        subscriber_id = int(subscriber.get("id") or 1)
        profile = get_profile_for_subscriber(subscriber_id)
        config = dict(profile["notification"])
        config["preferences"] = profile.get("preferences", {})
    except (FileNotFoundError, KeyError, ValueError) as exc:
        logger.warning(
            "subscriber_matcher_invalid_filter_config subscriber_id=%s error=%s",
            subscriber.get("id"),
            exc,
        )
        return []

    matches = []
    for row in rows:
        listing = dict(row)
        if not _created_after_notification_start(
            listing.get("created_at"), subscriber.get("notification_started_at")
        ):
            _record_rejection("before_notification_start", listing, stats=rejection_stats)
            continue
        if passes_hard_filters(listing, config, rejection_stats=rejection_stats):
            base_score = _to_float_or_none(listing.get("score")) or 0
            market_signal = market_value_signal(listing, market_baselines)
            listing["market_price_label"] = market_signal["label"]
            listing["market_price_delta_pct"] = market_signal["delta_pct"]
            listing["market_price_sample_size"] = market_signal["sample_size"]
            listing["final_match_score"] = base_score + market_signal["points"]
            if market_signal["points"]:
                adjustments = list(listing.get("adjustments") or [])
                delta = market_signal["delta_pct"]
                label = "Good market value" if market_signal["label"] == "good_value" else "Above market price"
                adjustments.append((f"{label} ({delta:+.1f}% vs area/size median)", market_signal["points"]))
                listing["adjustments"] = adjustments
            matches.append(listing)

    return sorted(
        matches,
        key=lambda listing: (
            float(listing.get("final_match_score") or 0),
            str(listing.get("created_at") or ""),
        ),
        reverse=True,
    )


def _created_after_notification_start(created_at, started_at) -> bool:
    if not started_at:
        return True
    if not created_at:
        return False
    try:
        created = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        started = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return created >= started
    except (TypeError, ValueError):
        return False

def passes_hard_filters(
    listing: dict,
    config: dict,
    *,
    rejection_stats: dict[str, int] | None = None,
) -> bool:
    if _normalize_text(listing.get("status")) != "new":
        return _record_rejection("status", listing, stats=rejection_stats)
    if _is_missing(listing.get("url")):
        return _record_rejection("url", listing, stats=rejection_stats)

    source_age = _to_float_or_none(listing.get("source_age_minutes"))
    if source_age is not None and source_age > MAX_SOURCE_AGE_MINUTES:
        return _record_rejection("stale_source_age", listing, stats=rejection_stats)

    # --- housing type ---
    housing_type = _normalize_text(listing.get("housing_type"))
    if not housing_type:
        return _record_rejection("housing_type", listing, stats=rejection_stats)
    allowed_housing_types = config.get("allowed_housing_types", ["apartment"])
    allowed_housing_types = {
        _normalize_text(value)
        for value in allowed_housing_types
        if _normalize_text(value)
    }
    if not allowed_housing_types:
        allowed_housing_types = {"apartment"}
    if housing_type not in allowed_housing_types:
        return _record_rejection(
            "housing_type",
            listing,
            stats=rejection_stats,
            details=f"housing_type={housing_type} allowed={sorted(allowed_housing_types)}",
        )

    preferences = config.get("preferences", {}) or {}
    areas = preferences.get("areas", {}) or {}
    area = _normalize_text(listing.get("area"))
    included_areas = {_normalize_text(value) for value in areas.get("include", []) if _normalize_text(value)}
    excluded_areas = {_normalize_text(value) for value in areas.get("exclude", []) if _normalize_text(value)}
    if included_areas and area not in included_areas:
        return _record_rejection("area", listing, stats=rejection_stats)
    if area and area in excluded_areas:
        return _record_rejection("area", listing, stats=rejection_stats)

    floor_mode, floor_bands, floor_min, floor_max = _normalize_floor_preferences(preferences.get("floor", {}))
    floor_number = _to_float_or_none(listing.get("floor_number"))
    if floor_number is not None:
        if floor_mode == "range":
            if floor_min is not None and floor_number < float(floor_min):
                return _record_rejection("floor", listing, stats=rejection_stats)
            if floor_max is not None and floor_number > float(floor_max):
                return _record_rejection("floor", listing, stats=rejection_stats)
        elif floor_mode == "bands":
            if _floor_band_from_number(floor_number) not in floor_bands:
                return _record_rejection("floor", listing, stats=rejection_stats)

    room_preferences = preferences.get("rooms", {}) or {}
    rooms = _to_float_or_none(listing.get("rooms"))
    if rooms is not None:
        if room_preferences.get("min") is not None and rooms < float(room_preferences["min"]):
            return _record_rejection("rooms", listing, stats=rejection_stats)
        if room_preferences.get("max") is not None and rooms > float(room_preferences["max"]):
            return _record_rejection("rooms", listing, stats=rejection_stats)

    amenities = preferences.get("amenities", {}) or {}
    for field, mode in amenities.items():
        if mode not in {"required", "avoid"}:
            continue
        value = _to_int_or_none(listing.get(field))
        # A required amenity must be explicitly confirmed. Unknown data must
        # not create a false-positive alert; unknown remains neutral for avoid.
        if mode == "required" and value != 1:
            return _record_rejection("amenity", listing, stats=rejection_stats, details=f"{field}=required")
        if mode == "avoid" and value == 1:
            return _record_rejection("amenity", listing, stats=rejection_stats, details=f"{field}=avoid")

    lease_preferences = preferences.get("lease", {}) or {}
    lease_min = _to_float_or_none(listing.get("lease_min_months"))
    lease_max = _to_float_or_none(listing.get("lease_max_months"))
    requested_min = lease_preferences.get("min")
    requested_max = lease_preferences.get("max")
    if requested_min is not None and lease_max is not None and lease_max < float(requested_min):
        return _record_rejection("lease", listing, stats=rejection_stats)
    if requested_max is not None and lease_min is not None and lease_min > float(requested_max):
        return _record_rejection("lease", listing, stats=rejection_stats)
    if lease_preferences.get("unlimited") and "unlimited" not in _normalize_text(listing.get("lease_type")):
        return _record_rejection("lease", listing, stats=rejection_stats)

    availability_preference = str(preferences.get("availability", "any") or "any").strip().lower()
    # A past availability date means the home may be available immediately;
    # it does not prove that the listing is rented. Listing freshness is
    # controlled by notification_started_at and sent-notification dedupe.
    if availability_preference != "any" and not _matches_availability(
        listing.get("available_from"), availability_preference
    ):
        return _record_rejection("availability", listing, stats=rejection_stats)

    # --- price ---
    total_monthly = _to_float_or_none(listing.get("total_monthly"))
    if total_monthly is None:
        return _record_rejection("price", listing, stats=rejection_stats, details="missing_total_monthly")

    max_price = config["max_price"]
    if total_monthly > max_price:
        return _record_rejection(
            "price",
            listing,
            stats=rejection_stats,
            details=f"total_monthly={total_monthly} max_price={max_price}",
        )

    # --- sqm ---
    sqm = _to_float_or_none(listing.get("sqm"))
    if sqm is None:
        return _record_rejection("sqm", listing, stats=rejection_stats, details="missing_sqm")

    min_sqm = config["min_sqm"]
    if sqm < min_sqm:
        return _record_rejection(
            "sqm",
            listing,
            stats=rejection_stats,
            details=f"sqm={sqm} min_sqm={min_sqm}",
        )

    # --- move-in ---
    move_in_price = _to_float_or_none(listing.get("move_in_price"))
    if move_in_price is not None:
        max_move_in = config["max_move_in"]
        if move_in_price > max_move_in:
            return _record_rejection(
                "move_in",
                listing,
                stats=rejection_stats,
                details=f"move_in_price={move_in_price} max_move_in={max_move_in}",
            )

    # --- student only ---
    include_student_only = config["include_student_only"]
    student_only = _to_int_or_none(listing.get("student_only")) or 0
    if not include_student_only and student_only == 1:
        return _record_rejection(
            "student_only",
            listing,
            stats=rejection_stats,
            details="student_only=1",
        )

    # --- score ---
    score = _to_float_or_none(listing.get("score"))
    if score is None:
        score = 0.0
    min_score = config["min_score"]
    if score < min_score:
        return _record_rejection(
            "score",
            listing,
            stats=rejection_stats,
            details=f"score={score} min_score={min_score}",
        )

    return True


def _normalize_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def _is_missing(value) -> bool:
    text = _normalize_text(value)
    return text in {"", "none", "null", "nan"}


def _to_float_or_none(value):
    if _is_missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _matches_availability(value, preference: str) -> bool:
    text = _normalize_text(value)
    if not text:
        return True
    if preference == "asap":
        if any(token in text for token in ("snarest", "asap", "immediate", "now", "hurtigst")):
            return True
        preference = "14d"
    try:
        parsed = _parse_available_date(text)
        if parsed is None:
            return True
        days = {"14d": 14, "30d": 30}.get(preference)
        if days is None and preference.endswith("d") and preference[:-1].isdigit():
            days = int(preference[:-1])
        if days is None:
            return True
        return parsed <= date.today() + timedelta(days=days)
    except (TypeError, ValueError):
        return True


def _parse_available_date(value) -> date | None:
    text = _normalize_text(value)
    if not text:
        return None
    normalized = text.replace(".", "-").replace("/", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y"):
        try:
            return datetime.strptime(normalized[:10], fmt).date()
        except ValueError:
            continue
    match = re.search(r"(\d{1,2})\.\s*([a-zæøå]+)\s+(\d{4})", text)
    if match:
        month = MONTH_NAMES.get(match.group(2))
        if month is not None:
            try:
                return date(int(match.group(3)), month, int(match.group(1)))
            except ValueError:
                return None
    return None


def _to_int_or_none(value):
    number = _to_float_or_none(value)
    if number is None:
        return None
    return int(number)
