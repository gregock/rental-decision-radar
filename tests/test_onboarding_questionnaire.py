import json
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.onboarding_questionnaire import (
    parse_housing_types,
    parse_max_move_in,
    parse_max_price,
    parse_floor,
    parse_min_score,
    parse_min_sqm,
    parse_include_student_only,
    process_onboarding_reply,
)
from scripts.onboarding_state import ensure_onboarding_schema, get_onboarding_state, upsert_onboarding_state
from scripts.profile_config import _validate_profile_payload


def test_housing_types_accepts_multiple_comma_aliases():
    parsed = parse_housing_types("flat, rooms, hus, rækkehus, apartment")
    assert parsed == ["apartment", "room", "house", "townhouse"]


def test_housing_types_rejects_invalid_value():
    try:
        parse_housing_types("apartment, castle")
        raised = False
    except ValueError as exc:
        raised = True
        assert "Invalid housing types" in str(exc)
    assert raised is True


def test_parsers_accept_valid_inputs():
    assert parse_max_price("12000") == 12000
    assert parse_max_move_in("50000") == 50000
    assert parse_min_sqm("27.5") == 27.5
    assert parse_include_student_only("sí") is True
    assert parse_include_student_only("no") is False
    assert parse_min_score("12.5") == 12.5
    assert parse_floor("ground, low") == ["ground", "low"]
    assert parse_floor("any") == []


def test_parsers_reject_invalid_inputs_with_useful_errors():
    cases = [
        (parse_max_price, "999", "Invalid max price"),
        (parse_max_move_in, "500000", "Invalid move-in price"),
        (parse_min_sqm, "999", "Invalid minimum size"),
        (parse_include_student_only, "maybe", "Invalid answer"),
        (parse_min_score, "999", "Invalid minimum score"),
    ]
    for parser, value, expected in cases:
        try:
            parser(value)
            raised = False
        except ValueError as exc:
            raised = True
            assert expected in str(exc)
        assert raised is True


def test_min_score_skip_default_becomes_zero():
    assert parse_min_score("skip") == 0.0
    assert parse_min_score("default") == 0.0


def test_process_onboarding_reply_advances_and_persists_answers(tmp_path):
    conn = sqlite3.connect(tmp_path / "onboarding_flow.db")
    ensure_onboarding_schema(conn)
    subscriber_id = 123
    upsert_onboarding_state(conn, subscriber_id, state="in_progress", current_step="housing_types", answers_json={})
    conn.commit()

    r1 = process_onboarding_reply(conn, subscriber_id, "apartment, rooms")
    conn.commit()
    s1 = get_onboarding_state(conn, subscriber_id)
    a1 = json.loads(s1["answers_json"])
    assert s1["current_step"] == "areas"
    assert a1["housing_types"] == ["apartment", "room"]
    assert "Step 2/11" in r1

    r2 = process_onboarding_reply(conn, subscriber_id, "valby, -bronshoj")
    conn.commit()
    s2 = get_onboarding_state(conn, subscriber_id)
    a2 = json.loads(s2["answers_json"])
    assert s2["current_step"] == "max_price"
    assert a2["areas"] == {"include": ["valby"], "exclude": ["bronshoj"]}
    assert "Step 3/11" in r2

    conn.close()


def test_invalid_reply_does_not_advance_step(tmp_path):
    conn = sqlite3.connect(tmp_path / "onboarding_invalid.db")
    ensure_onboarding_schema(conn)
    subscriber_id = 7
    upsert_onboarding_state(conn, subscriber_id, state="in_progress", current_step="max_price", answers_json={"housing_types": ["apartment"]})
    conn.commit()

    reply = process_onboarding_reply(conn, subscriber_id, "abc")
    conn.commit()

    state = get_onboarding_state(conn, subscriber_id)
    answers = json.loads(state["answers_json"])
    assert state["current_step"] == "max_price"
    assert "max_price" not in answers
    assert "Invalid max price" in reply

    conn.close()


def test_completion_sets_completed_and_final_profile_payload(tmp_path):
    conn = sqlite3.connect(tmp_path / "onboarding_complete.db")
    ensure_onboarding_schema(conn)
    subscriber_id = 55
    upsert_onboarding_state(conn, subscriber_id, state="in_progress", current_step="housing_types", answers_json={})
    conn.commit()

    inputs = [
        "apartment, room",
        "any",
        "12000",
        "25",
        "2,4",
        "skip",
        "asap",
        "12,",
        "no",
        "balcony=required,dishwasher=any,elevator=avoid",
        "ground, high",
    ]
    for text in inputs:
        _ = process_onboarding_reply(conn, subscriber_id, text)
        conn.commit()

    state = get_onboarding_state(conn, subscriber_id)
    answers = json.loads(state["answers_json"])

    assert state["state"] == "completed"
    assert state["current_step"] is None
    assert state["completed_at"] is not None
    assert "final_profile" in answers

    final_profile = answers["final_profile"]
    validated = _validate_profile_payload(final_profile, f"user_{subscriber_id}")
    assert validated["profile_id"] == f"user_{subscriber_id}"
    assert validated["notification"]["allowed_housing_types"] == ["apartment", "room"]
    assert validated["notification"]["max_move_in"] == 60000
    assert validated["notification"]["min_score"] == 1.0
    assert validated["preferences"]["amenities"] == {
        "balcony": "required",
        "elevator": "avoid",
    }
    assert validated["preferences"]["availability"] == "asap"
    assert validated["preferences"]["floor"] == ["ground", "high"]

    conn.close()


def test_process_onboarding_reply_when_not_in_progress(tmp_path):
    conn = sqlite3.connect(tmp_path / "onboarding_not_active.db")
    ensure_onboarding_schema(conn)

    reply = process_onboarding_reply(conn, 77, "hello")
    assert "Setup is not active" in reply

    conn.close()
