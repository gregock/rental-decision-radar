from __future__ import annotations

import json
from datetime import datetime, timezone
import re
import sqlite3
from typing import Any

from scripts.onboarding_state import get_onboarding_state, upsert_onboarding_state

STEPS = [
    "housing_types",
    "areas",
    "max_price",
    "min_sqm",
    "rooms",
    "max_move_in",
    "availability",
    "lease",
    "include_student_only",
    "amenities",
    "floor",
    ]

TOTAL_STEPS = len(STEPS)

STEP_QUESTIONS = {
    "housing_types": (
        f"Step 1/{TOTAL_STEPS} - What type of home are you looking for?\n"
        "Select one or more options below. Text fallback: apartment, room, house, townhouse."
    ),
    "areas": f"Step 2/{TOTAL_STEPS} - Which areas would you consider?\nChoose any area or select specific areas.",
    "max_price": f"Step 3/{TOTAL_STEPS} - What is the highest total monthly rent?\nChoose an amount or type your own in DKK.",
    "min_sqm": f"Step 4/{TOTAL_STEPS} - What is the smallest home you want?\nChoose a size or skip this filter.",
    "rooms": f"Step 5/{TOTAL_STEPS} - How many rooms would you consider?\nChoose one or more options, or skip.",
    "max_move_in": f"Step 6/{TOTAL_STEPS} - What is the most you can pay to move in?\nChoose an amount or skip for the default.",
    "availability": f"Step 7/{TOTAL_STEPS} - When do you want to move in?\nChoose any time, ASAP, or enter a number of days.",
    "lease": f"Step 8/{TOTAL_STEPS} - How long do you want to stay?\nChoose an option or skip.",
    "include_student_only": f"Step 9/{TOTAL_STEPS} - Should we include student-only homes?\nChoose yes or no.",
    "amenities": (
        f"Step 10/{TOTAL_STEPS} - Which features matter?\n"
        "Tap Must have, Any, or Avoid for each feature."
    ),
    "floor": (
        f"Step 11/{TOTAL_STEPS} - Which floor would you consider?\n"
        "Select one or more floor bands, or leave it on any."
    ),
}

HOUSING_ALIASES = {
    "flat": "apartment",
    "apartment": "apartment",
    "apartments": "apartment",
    "room": "room",
    "rooms": "room",
    "værelse": "room",
    "vaerelse": "room",
    "house": "house",
    "houses": "house",
    "hus": "house",
    "townhouse": "townhouse",
    "townhouses": "townhouse",
    "rækkehus": "townhouse",
    "raekkehus": "townhouse",
}

TRUE_VALUES = {"yes", "y", "true", "1", "si", "sí"}
FALSE_VALUES = {"no", "n", "false", "0"}
SKIP_VALUES = {"skip", "default", "any", "none", "no preference"}
PREFERENCE_FIELDS = {
    "balcony", "dishwasher", "elevator", "parking", "pets_allowed",
    "furnished", "washing_machine", "dryer", "charging_station",
}
FLOOR_OPTIONS = {
    "ground": {"label": "Ground floor", "aliases": {"ground", "ground floor", "0", "gf"}},
    "low": {"label": "1st-3rd floor", "aliases": {"low", "1-3", "1st-3rd", "1st-3rd floor"}},
    "mid": {"label": "4th-6th floor", "aliases": {"mid", "4-6", "4th-6th", "4th-6th floor"}},
    "high": {"label": "7th+ floor", "aliases": {"high", "7+", "7th+", "7th+ floor"}},
}
FLOOR_OPTION_CODES = tuple(FLOOR_OPTIONS.keys())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_numeric_text(text: str) -> str:
    return text.replace(" ", "").replace(",", ".")


def parse_housing_types(text: str) -> list[str]:
    parts = [part.strip().lower() for part in str(text or "").split(",")]
    parts = [part for part in parts if part]
    if not parts:
        raise ValueError("Invalid housing types. Use comma-separated values like: apartment, room")

    normalized: list[str] = []
    for part in parts:
        canonical = HOUSING_ALIASES.get(part)
        if canonical is None:
            raise ValueError("Invalid housing types. Use comma-separated values like: apartment, room")
        if canonical not in normalized:
            normalized.append(canonical)

    if not normalized:
        raise ValueError("Invalid housing types. Use comma-separated values like: apartment, room")
    return normalized


def parse_max_price(text: str) -> int:
    raw = str(text or "").strip()
    if not re.fullmatch(r"\d+", raw):
        raise ValueError("Invalid max price. Enter an integer DKK between 1000 and 100000.")
    value = int(raw)
    if value < 1000 or value > 100000:
        raise ValueError("Invalid max price. Enter an integer DKK between 1000 and 100000.")
    return value


def parse_max_move_in(text: str) -> int:
    raw = str(text or "").strip()
    if not re.fullmatch(r"\d+", raw):
        raise ValueError("Invalid move-in price. Enter an integer DKK between 0 and 300000.")
    value = int(raw)
    if value < 0 or value > 300000:
        raise ValueError("Invalid move-in price. Enter an integer DKK between 0 and 300000.")
    return value


def parse_min_sqm(text: str) -> float:
    raw = _normalize_numeric_text(str(text or "").strip())
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("Invalid minimum size. Enter a number between 0 and 300.") from exc
    if value < 0 or value > 300:
        raise ValueError("Invalid minimum size. Enter a number between 0 and 300.")
    return value


def parse_areas(text: str) -> dict[str, list[str]]:
    raw = str(text or "").strip().lower()
    if raw in SKIP_VALUES:
        return {"include": [], "exclude": []}
    include: list[str] = []
    exclude: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        target = exclude if value.startswith("-") else include
        value = value.lstrip("-").strip()
        if value and value not in target:
            target.append(value)
    if not include and not exclude:
        raise ValueError("Invalid areas. Use comma-separated names or type any.")
    return {"include": include, "exclude": exclude}


def parse_optional_range(text: str, label: str, maximum: float) -> dict[str, float | None]:
    raw = str(text or "").strip().lower()
    if raw in SKIP_VALUES:
        return {"min": None, "max": None}
    parts = [part.strip() for part in raw.split(",")]
    if len(parts) != 2:
        raise ValueError(f"Invalid {label}. Use min,max or type skip.")
    values: list[float | None] = []
    for part in parts:
        if part in {"", "-", "none"}:
            values.append(None)
            continue
        try:
            value = float(_normalize_numeric_text(part))
        except ValueError as exc:
            raise ValueError(f"Invalid {label}. Use min,max or type skip.") from exc
        if value < 0 or value > maximum:
            raise ValueError(f"Invalid {label}. Values must be between 0 and {maximum:g}.")
        values.append(value)
    if values[0] is not None and values[1] is not None and values[0] > values[1]:
        raise ValueError(f"Invalid {label}. Minimum cannot exceed maximum.")
    return {"min": values[0], "max": values[1]}


def parse_rooms(text: str) -> dict[str, float | None]:
    return parse_optional_range(text, "room range", 20)


def _normalize_floor_option(text: str) -> str | None:
    value = str(text or "").strip().lower()
    if value in SKIP_VALUES or value in {"any", "all"}:
        return None
    for code, details in FLOOR_OPTIONS.items():
        if value == code or value in details["aliases"]:
            return code
    return None


def parse_floor(text: str) -> list[str]:
    raw = str(text or "").strip().lower()
    if raw in SKIP_VALUES or raw in {"any", "all"}:
        return []

    numeric_parts = [part.strip() for part in raw.split(",")]
    if all(not part or part.replace(".", "", 1).isdigit() for part in numeric_parts):
        values: list[float | None] = []
        for part in numeric_parts:
            if not part:
                values.append(None)
                continue
            try:
                values.append(float(_normalize_numeric_text(part)))
            except ValueError:
                values.append(None)

        if len(values) == 1:
            number = values[0]
            if number is None:
                return []
            if number <= 0:
                return ["ground"]
            if number <= 3:
                return ["low"]
            if number <= 6:
                return ["mid"]
            return ["high"]

        if len(values) == 2:
            min_value, max_value = values
            if min_value is None and max_value is None:
                return []
            if min_value is not None and max_value is not None and min_value > max_value:
                raise ValueError("Invalid floor selection. Minimum cannot exceed maximum.")

            selected: list[str] = []
            lower = min_value if min_value is not None else 0
            upper = max_value if max_value is not None else 100
            if lower <= 0 <= upper:
                selected.append("ground")
            if lower <= 3 and upper >= 1:
                selected.append("low")
            if lower <= 6 and upper >= 4:
                selected.append("mid")
            if upper >= 7:
                selected.append("high")
            return selected

    selected: list[str] = []
    for part in raw.split(","):
        code = _normalize_floor_option(part)
        if code and code not in selected:
            selected.append(code)

    if not selected:
        raise ValueError("Invalid floor selection. Use ground, low, mid, high, or type any.")
    return selected


def format_floor_selection(values: Any) -> str:
    if isinstance(values, dict):
        min_value = values.get("min")
        max_value = values.get("max")
        min_text = "any" if min_value is None else str(int(min_value)) if float(min_value).is_integer() else str(min_value)
        max_text = "any" if max_value is None else str(int(max_value)) if float(max_value).is_integer() else str(max_value)
        return f"{min_text} to {max_text}"
    if isinstance(values, list):
        selected = []
        for value in values:
            code = _normalize_floor_option(value)
            if code and code not in selected:
                selected.append(code)
        if not selected:
            return "any"
        return ", ".join(FLOOR_OPTIONS[code]["label"] for code in selected)
    return "any"


def parse_availability(text: str) -> str:
    raw = str(text or "").strip().lower()
    if raw.isdigit():
        days = int(raw)
        if 1 <= days <= 365:
            return f"{days}d"
    aliases = {"any": "any", "skip": "any", "asap": "asap", "now": "asap", "14d": "14d", "14": "14d", "30d": "30d", "30": "30d"}
    if raw not in aliases:
        raise ValueError("Invalid availability. Use any, asap, 14d, or 30d.")
    return aliases[raw]


def parse_lease(text: str) -> dict[str, float | None]:
    raw = str(text or "").strip().lower()
    if raw in SKIP_VALUES or raw == "unlimited":
        return {"min": None, "max": None if raw != "unlimited" else None, "unlimited": raw == "unlimited"}
    parsed = parse_optional_range(raw, "lease range", 240)
    parsed["unlimited"] = False
    return parsed


def parse_amenities(text: str) -> dict[str, str]:
    raw = str(text or "").strip().lower()
    if raw in SKIP_VALUES:
        return {}
    result: dict[str, str] = {}
    for item in raw.split(","):
        if "=" not in item:
            raise ValueError("Invalid amenities. Use field=any|required|avoid separated by commas.")
        field, mode = [part.strip() for part in item.split("=", 1)]
        if field not in PREFERENCE_FIELDS or mode not in {"any", "required", "avoid"}:
            raise ValueError("Invalid amenities field or mode. Check the example and try again.")
        if mode != "any":
            result[field] = mode
    return result


def parse_include_student_only(text: str) -> bool:
    raw = str(text or "").strip().lower()
    if raw in TRUE_VALUES:
        return True
    if raw in FALSE_VALUES:
        return False
    raise ValueError("Invalid answer. Reply yes/no (or y/n, true/false).")


def parse_min_score(text: str) -> float:
    raw_text = str(text or "").strip().lower()
    if raw_text in {"skip", "default"}:
        return 0.0

    raw = _normalize_numeric_text(raw_text)
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("Invalid minimum score. Enter a number between -100 and 100, or type default.") from exc

    if value < -100 or value > 100:
        raise ValueError("Invalid minimum score. Enter a number between -100 and 100, or type default.")
    return value


def _parse_answers_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(parsed, dict):
        return parsed
    return {}


def get_progress(answers: dict[str, Any]) -> tuple[int, int]:
    completed = sum(1 for step in STEPS if step in answers)
    return completed, len(STEPS)


def get_question_for_step(step: str) -> str:
    return STEP_QUESTIONS.get(step, "Setup step not recognized.")


def _next_step(current_step: str) -> str | None:
    try:
        idx = STEPS.index(current_step)
    except ValueError:
        return None
    if idx + 1 >= len(STEPS):
        return None
    return STEPS[idx + 1]


def _final_profile_payload(subscriber_id: int, answers: dict[str, Any]) -> dict[str, Any]:
    max_move_in = answers.get("max_move_in", 60000)
    min_score = answers.get("min_score", 1.0)
    if not isinstance(max_move_in, (int, float)):
        max_move_in = 60000
    if not isinstance(min_score, (int, float)):
        min_score = 1.0
    return {
        "profile_id": f"user_{subscriber_id}",
        "notification": {
            "allowed_housing_types": answers["housing_types"],
            "max_price": answers["max_price"],
            "min_sqm": answers["min_sqm"],
            "include_student_only": answers["include_student_only"],
            "max_move_in": max_move_in,
            "min_score": min_score,
        },
        "preferences": {
            "areas": answers.get("areas", {"include": [], "exclude": []}),
            "amenities": answers.get("amenities", {}),
            "floor": answers.get("floor", []),
            "rooms": answers.get("rooms", {"min": None, "max": None}),
            "availability": answers.get("availability", "any"),
            "lease": answers.get("lease", {"min": None, "max": None, "unlimited": False}),
        },
    }


def _advance_after_answer(
    conn: sqlite3.Connection,
    subscriber_id: int,
    current_step: str,
    answers: dict[str, Any],
    parsed: Any,
) -> str:
    answers[current_step] = parsed
    next_step = _next_step(current_step)

    if next_step is None:
        final_profile = _final_profile_payload(subscriber_id, answers)
        answers["final_profile"] = final_profile
        now = _now_iso()
        upsert_onboarding_state(
            conn,
            subscriber_id,
            state="completed",
            current_step=None,
            answers_json=answers,
            completed_at=now,
            updated_at=now,
        )
        return "Setup completed.\nYour onboarding answers are saved."

    now = _now_iso()
    upsert_onboarding_state(
        conn,
        subscriber_id,
        state="in_progress",
        current_step=next_step,
        answers_json=answers,
        updated_at=now,
    )

    completed, total = get_progress(answers)
    return f"Saved ({completed}/{total}).\n\n{get_question_for_step(next_step)}"


def commit_onboarding_answer(conn: sqlite3.Connection, subscriber_id: int, current_step: str, parsed: Any) -> str:
    state = get_onboarding_state(conn, subscriber_id)
    answers = _parse_answers_json(state.get("answers_json"))
    return _advance_after_answer(conn, subscriber_id, current_step, answers, parsed)


def process_onboarding_reply(conn: sqlite3.Connection, subscriber_id: int, text: str) -> str:
    state = get_onboarding_state(conn, subscriber_id)

    if state["state"] != "in_progress" or not state["current_step"]:
        return "Setup is not active. Use /setup to begin."

    current_step = state["current_step"]
    answers = _parse_answers_json(state.get("answers_json"))

    try:
        if current_step == "housing_types":
            parsed = parse_housing_types(text)
        elif current_step == "areas":
            parsed = parse_areas(text)
        elif current_step == "max_price":
            parsed = parse_max_price(text)
        elif current_step == "max_move_in":
            parsed = 60000 if str(text or "").strip().lower() in SKIP_VALUES else parse_max_move_in(text)
        elif current_step == "min_sqm":
            parsed = 0.0 if str(text or "").strip().lower() in SKIP_VALUES else parse_min_sqm(text)
        elif current_step == "rooms":
            parsed = parse_rooms(text)
        elif current_step == "include_student_only":
            parsed = parse_include_student_only(text)
        elif current_step == "availability":
            parsed = parse_availability(text)
        elif current_step == "lease":
            parsed = parse_lease(text)
        elif current_step == "amenities":
            parsed = parse_amenities(text)
        elif current_step == "floor":
            parsed = parse_floor(text)
        elif current_step == "min_score":
            parsed = parse_min_score(text)
        else:
            return "Unknown setup step. Use /reset_preferences and /setup to restart."
    except ValueError as exc:
        return f"{exc}\n\n{get_question_for_step(current_step)}"
    return _advance_after_answer(conn, subscriber_id, current_step, answers, parsed)
