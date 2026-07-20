from datetime import date, timedelta
import math
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.rank import explain_score, score_available_from, score_listing


def test_numeric_strings_are_treated_as_numbers():
    row = {
        "total_monthly": "9230",
        "sqm": "40",
        "floor_number": "4",
        "elevator": 1,
        "area": "copenhagen_n",
        "city": "København",
    }

    labels = {label: points for label, points in explain_score(row)}

    assert labels["Area (Top priority)"] == 18
    assert labels["Size (30-60 m²)"] == 5
    assert labels["Price (≤ 9,500)"] == 10


def test_nan_values_are_treated_as_missing():
    row = {
        "total_monthly": math.nan,
        "monthly_rent": math.nan,
        "sqm": math.nan,
        "area": None,
        "city": None,
    }

    labels = {label: points for label, points in explain_score(row)}

    assert "Price (>11,000)" not in labels
    assert labels["Missing price data"] == -10
    assert labels["Missing size data"] == -10


def test_unknown_elevator_with_high_floor_is_neutral():
    row = {
        "total_monthly": 9000,
        "sqm": 40,
        "floor_number": 4,
        "elevator": None,
        "area": "valby",
        "city": "København",
    }

    labels = [label for label, _ in explain_score(row)]

    assert "High floor (no elevator)" not in labels
    assert "High floor (4) with elevator" not in labels
    assert "Elevator" not in labels


def test_property_type_has_no_score_effect():
    room_score = score_listing({"listing_type": "room", "area": "copenhagen_n", "city": "København"})
    apartment_score = score_listing({"listing_type": "apartment", "area": "copenhagen_n", "city": "København"})

    assert room_score == apartment_score


def test_housing_type_vaerelse_gets_room_penalty():
    labels = {label: points for label, points in explain_score({"housing_type": "Værelse"})}

    assert labels["Room / shared living"] == -18


def test_housing_type_vaerelse_lowercase_gets_room_penalty():
    labels = {label: points for label, points in explain_score({"housing_type": "værelse"})}

    assert labels["Room / shared living"] == -18


def test_housing_type_vaerelse_with_whitespace_gets_room_penalty():
    labels = {label: points for label, points in explain_score({"housing_type": " Værelse "})}

    assert labels["Room / shared living"] == -18


def test_normal_housing_type_gets_no_room_penalty():
    labels = [label for label, _ in explain_score({"housing_type": "Lejlighed"})]

    assert "Room / shared living" not in labels


def test_room_penalty_stacks_with_micro_unit_penalty():
    labels = {label: points for label, points in explain_score({"housing_type": "Værelse", "sqm": 14, "total_monthly": 8500})}

    assert labels["Room / shared living"] == -18
    assert labels["Micro-unit (<20 m², affordable)"] == -6
    assert labels["Extreme micro-unit (<15 m²)"] == -8


def test_location_top_tier_scores_18():
    labels = {label: points for label, points in explain_score({"area": "copenhagen_k", "city": "København"})}

    assert labels["Area (Top priority)"] == 18


def test_nordvest_is_now_very_strong_not_top_tier():
    labels = {label: points for label, points in explain_score({"area": "nordvest", "city": "København"})}

    assert labels["Area (Very strong area)"] == 12


def test_valby_is_now_acceptable():
    labels = {label: points for label, points in explain_score({"area": "valby", "city": "København"})}

    assert labels["Area (Acceptable area)"] == 6


def test_copenhagen_s_is_now_acceptable():
    labels = {label: points for label, points in explain_score({"area": "copenhagen_s", "city": "København"})}

    assert labels["Area (Acceptable area)"] == 6


def test_location_very_strong_scores_12():
    labels = {label: points for label, points in explain_score({"area": "frederiksberg", "city": "Frederiksberg"})}

    assert labels["Area (Very strong area)"] == 12


def test_location_acceptable_scores_6():
    labels = {label: points for label, points in explain_score({"area": "copenhagen_sv", "city": "København"})}

    assert labels["Area (Acceptable area)"] == 6


def test_unknown_urban_fallback_scores_2():
    labels = {label: points for label, points in explain_score({"area": None, "city": "København"})}

    assert labels["City anchor (Urban fallback)"] == 2


def test_unknown_location_scores_minus_6():
    labels = {label: points for label, points in explain_score({"area": None, "city": "Roskilde"})}

    assert labels["Location unknown"] == -6


def test_city_fallback_is_weaker_than_true_area_match():
    area_labels = {label: points for label, points in explain_score({"area": "copenhagen_o", "city": "København"})}
    city_labels = {label: points for label, points in explain_score({"area": None, "city": "København"})}

    assert area_labels["Area (Top priority)"] > city_labels["City anchor (Urban fallback)"]


def test_price_thresholds():
    assert dict(explain_score({"total_monthly": 8500}))["Price (≤ 8,500)"] == 15
    assert dict(explain_score({"total_monthly": 9500}))["Price (≤ 9,500)"] == 10
    assert dict(explain_score({"total_monthly": 10000}))["Price (≤ 10,000)"] == 5
    assert dict(explain_score({"total_monthly": 10500}))["Price (10,001-11,000)"] == -5
    assert dict(explain_score({"total_monthly": 12000}))["Price (>11,000)"] == -15


def test_move_in_price_low_gets_plus_3():
    labels = {label: points for label, points in explain_score({"move_in_price": 30000})}

    assert labels["Low move-in price"] == 3


def test_move_in_price_typical_is_neutral():
    labels = {label: points for label, points in explain_score({"move_in_price": 35000})}

    assert labels["Typical move-in price"] == 0


def test_move_in_price_high_gets_minus_3():
    labels = {label: points for label, points in explain_score({"move_in_price": 45000})}

    assert labels["High move-in price"] == -3


def test_move_in_price_very_high_gets_minus_6():
    labels = {label: points for label, points in explain_score({"move_in_price": 45001})}

    assert labels["Very high move-in price"] == -6


def test_missing_move_in_price_is_neutral():
    labels = [label for label, _ in explain_score({})]

    assert "Low move-in price" not in labels
    assert "Typical move-in price" not in labels
    assert "High move-in price" not in labels
    assert "Very high move-in price" not in labels


def test_invalid_and_nan_move_in_price_are_neutral():
    invalid_labels = [label for label, _ in explain_score({"move_in_price": "not-a-number"})]
    nan_labels = [label for label, _ in explain_score({"move_in_price": math.nan})]

    assert "Low move-in price" not in invalid_labels
    assert "Typical move-in price" not in invalid_labels
    assert "High move-in price" not in invalid_labels
    assert "Very high move-in price" not in invalid_labels
    assert "Low move-in price" not in nan_labels
    assert "Typical move-in price" not in nan_labels
    assert "High move-in price" not in nan_labels
    assert "Very high move-in price" not in nan_labels


def test_size_thresholds():
    assert dict(explain_score({"sqm": 25}))["Size (20-29 m²)"] == -4
    assert dict(explain_score({"sqm": 40}))["Size (30-60 m²)"] == 5
    assert dict(explain_score({"sqm": 61}))["Size (>60 m²)"] == 10


def test_micro_unit_affordable_gets_minus_6():
    labels = {label: points for label, points in explain_score({"sqm": 19, "total_monthly": 8500})}

    assert labels["Micro-unit (<20 m², affordable)"] == -6


def test_micro_unit_mid_price_gets_minus_10():
    labels = {label: points for label, points in explain_score({"sqm": 19, "total_monthly": 9500})}

    assert labels["Micro-unit (<20 m², mid-price)"] == -10


def test_micro_unit_expensive_gets_minus_22():
    labels = {label: points for label, points in explain_score({"sqm": 19, "total_monthly": 9600})}

    assert labels["Micro-unit (<20 m², expensive)"] == -22


def test_micro_unit_missing_price_gets_minus_15():
    labels = {label: points for label, points in explain_score({"sqm": 19})}

    assert labels["Micro-unit (<20 m², missing price)"] == -15


def test_extreme_micro_unit_gets_extra_minus_8_penalty():
    labels = {label: points for label, points in explain_score({"sqm": 14, "total_monthly": 8500})}

    assert labels["Micro-unit (<20 m², affordable)"] == -6
    assert labels["Extreme micro-unit (<15 m²)"] == -8


def test_non_micro_size_thresholds_remain_unchanged():
    assert dict(explain_score({"sqm": 25}))["Size (20-29 m²)"] == -4
    assert dict(explain_score({"sqm": 40}))["Size (30-60 m²)"] == 5
    assert dict(explain_score({"sqm": 61}))["Size (>60 m²)"] == 10


def test_snarest_muligt_scores_as_asap():
    assert score_available_from("Snarest muligt") == 10


def test_nu_scores_as_asap():
    assert score_available_from("Nu") == 10


def test_ledig_nu_scores_as_asap():
    assert score_available_from("ledig nu") == 10


def test_move_in_within_14_days_scores_7():
    target = (date.today() + timedelta(days=10)).strftime("%d.%m.%Y")
    assert score_available_from(target) == 7


def test_move_in_within_30_days_scores_4():
    target = (date.today() + timedelta(days=20)).strftime("%d.%m.%Y")
    assert score_available_from(target) == 4


def test_move_in_after_30_days_is_neutral():
    target = (date.today() + timedelta(days=45)).strftime("%d.%m.%Y")
    assert score_available_from(target) == 0


def test_danish_month_name_date_is_supported():
    target = (date.today() + timedelta(days=20)).strftime("%d. %B %Y").lower()
    month_map = {
        "january": "januar",
        "february": "februar",
        "march": "marts",
        "may": "maj",
        "june": "juni",
        "july": "juli",
        "october": "oktober",
    }
    for en, da in month_map.items():
        target = target.replace(en, da)
    assert score_available_from(target) == 4


def test_lease_under_6_months_is_near_reject():
    labels = {label: points for label, points in explain_score({"lease_min_months": 5})}

    assert labels["Lease (<6 months)"] == -25


def test_lease_6_to_11_months_is_negative():
    labels = {label: points for label, points in explain_score({"lease_min_months": 6})}

    assert labels["Lease (6-11 months)"] == -8


def test_lease_12_plus_months_is_positive():
    labels = {label: points for label, points in explain_score({"lease_min_months": 12})}

    assert labels["Lease (12+ months)"] == 3


def test_unlimited_lease_is_positive():
    labels = {label: points for label, points in explain_score({"lease_type": "unlimited"})}

    assert labels["Lease (Unlimited)"] == 6


def test_free_contact_is_neutral():
    labels = [label for label, _ in explain_score({"free_contact": 1})]

    assert "Free contact" not in labels


def test_shareable_is_minus_1():
    labels = {label: points for label, points in explain_score({"shareable": 1})}

    assert labels["Shareable"] == -1


def test_student_only_is_minus_30():
    labels = {label: points for label, points in explain_score({"student_only": 1})}

    assert labels["Student-only"] == -30


def test_golden_room_student_micro_short_lease_is_strongly_negative():
    row = {
        "housing_type": "Værelse",
        "student_only": 1,
        "sqm": 14,
        "total_monthly": 9500,
        "lease_min_months": 5,
        "area": None,
        "city": "Roskilde",
    }

    score = score_listing(row)

    # Freeze current behavior as a strongly negative candidate profile.
    assert score <= -80



def test_golden_large_cheap_room_can_still_score_high():
    row = {
        "housing_type": "Værelse",
        "student_only": 0,
        "sqm": 65,
        "total_monthly": 8000,
        "lease_type": "unlimited",
        "area": "copenhagen_n",
        "city": "København",
    }

    score = score_listing(row)

    assert score >= 25



def test_golden_good_apartment_scores_high():
    row = {
        "housing_type": "apartment",
        "student_only": 0,
        "sqm": 55,
        "total_monthly": 9000,
        "move_in_price": 28000,
        "lease_type": "unlimited",
        "area": "copenhagen_o",
        "city": "København",
        "balcony": 1,
        "dishwasher": 1,
    }

    score = score_listing(row)

    assert score >= 40



def test_currently_house_and_townhouse_are_not_penalized_vs_apartment():
    # Freeze current behavior: rank.py only applies a shared-living penalty for
    # housing_type="værelse" and does not apply explicit house/townhouse penalties.
    base = {
        "area": "copenhagen_n",
        "city": "København",
        "sqm": 50,
        "total_monthly": 9000,
    }

    apartment = score_listing({**base, "housing_type": "apartment"})
    house = score_listing({**base, "housing_type": "house"})
    townhouse = score_listing({**base, "housing_type": "townhouse"})

    assert house == apartment
    assert townhouse == apartment
