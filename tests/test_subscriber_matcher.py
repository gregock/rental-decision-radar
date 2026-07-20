from __future__ import annotations

import copy
import logging
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.subscriber_matcher import passes_hard_filters
from scripts.profile_config import load_profile


def _base_config() -> dict:
    return {
        "max_price": 20000,
        "min_score": 10,
        "min_sqm": 15,
        "max_move_in": 60000,
        "include_student_only": True,
    }


def _base_listing() -> dict:
    return {
        "case_number": "case-1",
        "status": "new",
        "url": "https://www.sourceprovider.dk/lejligheder/kobenhavn/123-id-999/",
        "housing_type": "apartment",
        "total_monthly": 15000,
        "sqm": 45,
        "move_in_price": 50000,
        "student_only": 0,
        "score": 42,
    }


def _eval(listing_overrides: dict | None = None, config_overrides: dict | None = None) -> bool:
    listing = copy.deepcopy(_base_listing())
    config = copy.deepcopy(_base_config())
    if listing_overrides:
        listing.update(listing_overrides)
    if config_overrides:
        config.update(config_overrides)
    return passes_hard_filters(listing, config)


def test_rejects_status_not_new():
    result = _eval({"status": "contacted"})
    assert result is False



def test_rejects_missing_url():
    result = _eval({"url": None})
    assert result is False



def test_rejects_housing_type_not_apartment():
    result = _eval({"housing_type": "room"})
    assert result is False


def test_baseline_profile_rejects_room():
    profile = load_profile("baseline")
    listing = _base_listing()
    listing["housing_type"] = "room"
    result = passes_hard_filters(listing, profile["notification"])
    assert result is False


def test_baseline_profile_accepts_valid_apartment():
    profile = load_profile("baseline")
    listing = _base_listing()
    # Align test listing with current baseline thresholds from profile config.
    listing["total_monthly"] = min(listing["total_monthly"], profile["notification"]["max_price"])
    listing["sqm"] = max(listing["sqm"], profile["notification"]["min_sqm"])
    listing["score"] = max(listing["score"], profile["notification"]["min_score"])
    listing["move_in_price"] = min(listing["move_in_price"], profile["notification"]["max_move_in"])
    listing["student_only"] = 0 if profile["notification"]["include_student_only"] else 0
    result = passes_hard_filters(listing, profile["notification"])
    assert result is True


def test_default_profile_allows_all_supported_housing_types_when_other_gates_pass():
    profile = load_profile("default")
    config = profile["notification"]

    for housing_type in ["apartment", "room", "house", "townhouse"]:
        listing = _base_listing()
        listing["housing_type"] = housing_type
        listing["total_monthly"] = 12000
        listing["sqm"] = 30
        listing["move_in_price"] = 30000
        listing["score"] = 15
        listing["student_only"] = 1
        assert passes_hard_filters(listing, config) is True



def test_rejects_price_above_max_price():
    result = _eval({"total_monthly": 21000})
    assert result is False



def test_rejects_sqm_below_min_sqm():
    result = _eval({"sqm": 14})
    assert result is False



def test_rejects_move_in_price_above_max_move_in():
    result = _eval({"move_in_price": 61000})
    assert result is False



def test_rejects_student_only_when_filter_disables_it():
    result = _eval({"student_only": 1}, {"include_student_only": False})
    assert result is False



def test_rejects_score_below_min_score():
    result = _eval({"score": 9})
    assert result is False



def test_accepts_valid_apartment_passing_all_filters():
    result = _eval()
    assert result is True


def test_rejections_do_not_write_to_stdout_and_are_logged_at_debug(capsys, caplog):
    with caplog.at_level(logging.DEBUG, logger="scripts.subscriber_matcher"):
        result = _eval({"total_monthly": 21000})

    captured = capsys.readouterr()

    assert result is False
    assert captured.out == ""
    assert "subscriber_matcher_skip reason=price" in caplog.text


def test_accepts_room_when_allowed_housing_types_includes_room():
    result = _eval(
        {"housing_type": "room"},
        {"allowed_housing_types": ["apartment", "room"]},
    )
    assert result is True


def test_room_only_profile_rejects_apartment_and_accepts_room():
    room_only_config = {
        "allowed_housing_types": ["room"],
        "max_price": 20000,
        "max_move_in": 60000,
        "min_score": 10,
        "min_sqm": 15,
        "include_student_only": True,
    }

    apartment_listing = _base_listing()
    apartment_listing["housing_type"] = "apartment"
    room_listing = _base_listing()
    room_listing["housing_type"] = "room"

    assert passes_hard_filters(apartment_listing, room_only_config) is False
    assert passes_hard_filters(room_listing, room_only_config) is True



def test_skip_reason_not_exposed_by_current_api():
    # Current matcher API returns only bool (no structured reason string/code).
    # We freeze this behavior pre-refactor; reason-level assertions are not possible yet.
    result = _eval({"status": "archived"})
    assert isinstance(result, bool)


def test_area_and_amenity_preferences_are_optional_hard_filters():
    config = {
        "allowed_housing_types": ["apartment"],
        "max_price": 20000,
        "max_move_in": 60000,
        "min_score": 10,
        "min_sqm": 15,
        "include_student_only": True,
        "preferences": {
            "areas": {"include": ["valby"], "exclude": []},
            "amenities": {"balcony": "required", "dishwasher": "avoid"},
            "floor": {"min": 1, "max": 4},
            "rooms": {"min": 2, "max": None},
        },
    }
    listing = _base_listing()
    listing.update({"area": "valby", "balcony": 1, "dishwasher": 0, "floor_number": 2, "rooms": 2})
    assert passes_hard_filters(listing, config) is True
    listing["area"] = "vanlose"
    assert passes_hard_filters(listing, config) is False


def test_floor_band_preferences_accept_matching_bands_and_reject_others():
    config = _base_config()
    config["preferences"] = {
        "floor": ["ground", "mid"],
    }

    listing = _base_listing()
    listing["floor_number"] = 4
    assert passes_hard_filters(listing, config) is True

    listing["floor_number"] = 2
    assert passes_hard_filters(listing, config) is False


def test_floor_range_preferences_still_work_for_legacy_payloads():
    config = _base_config()
    config["preferences"] = {
        "floor": {"min": 1, "max": 4},
    }

    listing = _base_listing()
    listing["floor_number"] = 2
    assert passes_hard_filters(listing, config) is True

    listing["floor_number"] = 6
    assert passes_hard_filters(listing, config) is False


def test_unknown_amenity_rejects_required_preference():
    config = _base_config()
    config["preferences"] = {"amenities": {"elevator": "required"}}
    listing = _base_listing()
    listing["elevator"] = None
    assert passes_hard_filters(listing, config) is False


def test_unknown_amenity_stays_neutral_for_avoid_preference():
    config = _base_config()
    config["preferences"] = {"amenities": {"elevator": "avoid"}}
    listing = _base_listing()
    listing["elevator"] = None
    assert passes_hard_filters(listing, config) is True


def test_availability_preference_filters_known_dates_and_keeps_unknown_neutral():
    config = _base_config()
    config["preferences"] = {"availability": "14d"}
    listing = _base_listing()
    listing["available_from"] = "2099-01-01"
    assert passes_hard_filters(listing, config) is False
    listing["available_from"] = "not parsed"
    assert passes_hard_filters(listing, config) is True


def test_past_availability_is_kept_as_potentially_available_now():
    listing = _base_listing()
    listing["available_from"] = "1. juni 2026"
    assert passes_hard_filters(listing, _base_config()) is True


def test_old_source_listing_is_rejected_when_age_is_known():
    listing = _base_listing()
    listing["source_age_minutes"] = 48 * 60 + 1
    assert passes_hard_filters(listing, _base_config()) is False


def test_unknown_source_age_stays_neutral():
    listing = _base_listing()
    listing["source_age_minutes"] = None
    assert passes_hard_filters(listing, _base_config()) is True
