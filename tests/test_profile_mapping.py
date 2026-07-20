import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import profile_config
from scripts.subscriber_matcher import passes_hard_filters


def _base_listing() -> dict:
    return {
        "case_number": "case-1",
        "status": "new",
        "url": "https://www.sourceprovider.dk/lejligheder/kobenhavn/123-id-999/",
        "housing_type": "apartment",
        "total_monthly": 9000,
        "sqm": 45,
        "move_in_price": 30000,
        "student_only": 0,
        "score": 42,
    }


def _write_profile(profiles_dir: Path, profile_id: str, allowed_housing_types: list[str]):
    profiles_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "profile_id": profile_id,
        "notification": {
            "allowed_housing_types": allowed_housing_types,
            "max_price": 1000000,
            "max_move_in": 1000000,
            "min_score": 0,
            "min_sqm": 0,
            "include_student_only": True,
        },
    }
    (profiles_dir / f"{profile_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_unmapped_subscriber_defaults_to_baseline_and_rejects_room(tmp_path, monkeypatch):
    # No mapping file => safe default must remain baseline.
    map_path = tmp_path / "missing_subscriber_profiles.json"
    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile = profile_config.get_profile_for_subscriber(1)
    listing = _base_listing()
    listing["housing_type"] = "room"

    assert profile["profile_id"] == "baseline"
    assert passes_hard_filters(listing, profile["notification"]) is False


def test_mapped_subscriber_default_profile_accepts_all_supported_housing_types(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "default", ["apartment", "room", "house", "townhouse"])

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps(
            {
                "default_profile_id": "baseline",
                "subscriber_profiles": {"2": "default"},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile = profile_config.get_profile_for_subscriber(2)
    config = profile["notification"]

    for housing_type in ["apartment", "room", "house", "townhouse"]:
        listing = _base_listing()
        listing["housing_type"] = housing_type
        assert passes_hard_filters(listing, config) is True


def test_room_only_profile_mapping_accepts_room_and_rejects_apartment(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "room_only", ["room"])

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps(
            {
                "default_profile_id": "baseline",
                "subscriber_profiles": {"3": "room_only"},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile = profile_config.get_profile_for_subscriber(3)

    apartment = _base_listing()
    apartment["housing_type"] = "apartment"
    room = _base_listing()
    room["housing_type"] = "room"

    assert passes_hard_filters(apartment, profile["notification"]) is False
    assert passes_hard_filters(room, profile["notification"]) is True


def test_unknown_mapped_profile_falls_back_to_baseline(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "profiles"
    _write_profile(profiles_dir, "baseline", ["apartment"])

    map_path = tmp_path / "subscriber_profiles.json"
    map_path.write_text(
        json.dumps(
            {
                "default_profile_id": "baseline",
                "subscriber_profiles": {"4": "does_not_exist"},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(profile_config, "SUBSCRIBER_DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(profile_config, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(profile_config, "SUBSCRIBER_PROFILE_MAP_PATH", map_path)

    profile = profile_config.get_profile_for_subscriber(4)
    listing = _base_listing()
    listing["housing_type"] = "room"

    assert profile["profile_id"] == "baseline"
    assert passes_hard_filters(listing, profile["notification"]) is False
