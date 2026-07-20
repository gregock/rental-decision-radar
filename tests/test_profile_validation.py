from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import profile_config


def _write_profile(profiles_dir: Path, profile_id: str, notification: dict, *, file_name: str | None = None):
    profiles_dir.mkdir(parents=True, exist_ok=True)
    payload = {"profile_id": profile_id, "notification": notification}
    target = profiles_dir / f"{file_name or profile_id}.json"
    target.write_text(json.dumps(payload), encoding="utf-8")


def _valid_notification():
    return {
        "allowed_housing_types": ["apartment"],
        "max_price": 12000,
        "max_move_in": 60000,
        "min_score": 10,
        "min_sqm": 20,
        "include_student_only": False,
    }


def test_valid_baseline_and_default_profiles_pass_validation(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())
    _write_profile(
        profiles_dir,
        "default",
        {
            "allowed_housing_types": ["apartment", "room", "house", "townhouse"],
            "max_price": 1000000,
            "max_move_in": 1000000,
            "min_score": 0,
            "min_sqm": 0,
            "include_student_only": True,
        },
    )

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    assert profile_config.load_profile("baseline")["profile_id"] == "baseline"
    assert profile_config.load_profile("default")["profile_id"] == "default"


def test_missing_required_field_invalidates_profile(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())

    invalid_notification = _valid_notification()
    invalid_notification.pop("max_price")
    _write_profile(profiles_dir, "broken", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"
    assert "profile_loader_fallback reason=invalid_profile_payload" in caplog.text


def test_invalid_housing_type_invalidates_profile(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())

    invalid_notification = _valid_notification()
    invalid_notification["allowed_housing_types"] = ["castle"]
    _write_profile(profiles_dir, "broken", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"
    assert "profile_loader_fallback reason=invalid_profile_payload" in caplog.text


def test_empty_allowed_housing_types_invalidates_profile(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())

    invalid_notification = _valid_notification()
    invalid_notification["allowed_housing_types"] = []
    _write_profile(profiles_dir, "broken", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"


def test_profile_id_mismatch_invalidates_profile(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())
    _write_profile(profiles_dir, "wrong-inside", _valid_notification(), file_name="broken")

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"


def test_invalid_threshold_type_invalidates_profile(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())

    invalid_notification = _valid_notification()
    invalid_notification["max_price"] = "not-a-number"
    _write_profile(profiles_dir, "broken", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"


def test_invalid_subscriber_profiles_mapping_logs_warning_and_falls_back(tmp_path, monkeypatch, caplog):
    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps(
            {
                "default_profile_id": "",  # invalid
                "subscriber_profiles": {
                    "abc": "default",  # invalid subscriber id key
                    "2": "",  # invalid profile id value
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    with caplog.at_level(logging.WARNING):
        default_id, mapping = profile_config._load_json_profile_mapping()

    assert default_id == "baseline"
    assert mapping == {}
    assert "subscriber_profile_map_invalid_default" in caplog.text
    assert "subscriber_profile_map_skip_invalid_entry" in caplog.text


def test_invalid_requested_profile_falls_back_to_baseline(tmp_path, monkeypatch, caplog):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", _valid_notification())

    invalid_notification = _valid_notification()
    invalid_notification["include_student_only"] = "true"
    _write_profile(profiles_dir, "broken", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    with caplog.at_level(logging.WARNING):
        profile = profile_config.load_profile("broken")

    assert profile["profile_id"] == "baseline"
    assert "profile_loader_fallback reason=invalid_profile_payload requested_profile_id=broken" in caplog.text


def test_invalid_baseline_profile_fails_loudly(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "profiles"
    invalid_notification = _valid_notification()
    invalid_notification["allowed_housing_types"] = ["invalid"]
    _write_profile(profiles_dir, "baseline", invalid_notification)

    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)

    try:
        profile_config.load_profile("baseline")
        raised = False
    except ValueError:
        raised = True

    assert raised is True
