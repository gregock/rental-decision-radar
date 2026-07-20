from __future__ import annotations
from datetime import date
import math
import re
import sqlite3
from typing import Optional, Tuple

try:
    from db import DB_PATH, get_connection
    from source_adapter import derive_listing_type_from_url
except ModuleNotFoundError:
    from scripts.db import DB_PATH, get_connection
    from scripts.source_adapter import derive_listing_type_from_url


MONTH_MAP = {
    "januar": 1,
    "january": 1,
    "februar": 2,
    "february": 2,
    "marts": 3,
    "march": 3,
    "april": 4,
    "maj": 5,
    "may": 5,
    "juni": 6,
    "june": 6,
    "juli": 7,
    "july": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "october": 10,
    "november": 11,
    "december": 12,
}


def _safe_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def _normalize_number(value) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, float):
        return None if math.isnan(value) else value
    if isinstance(value, int):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            parsed = float(stripped)
        except ValueError:
            return None
        return None if math.isnan(parsed) else parsed
    return None


def _normalize_int_like(value) -> Optional[int]:
    normalized = _normalize_number(value)
    if normalized is None:
        return None
    if normalized.is_integer():
        return int(normalized)
    return normalized


def _format_number_label(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _area_contribution(area_text: str, city_text: str) -> Optional[Tuple[str, int]]:
    if area_text in {"copenhagen_k", "copenhagen_n", "copenhagen_o"}:
        return ("Area (Top priority)", 18)
    if area_text in {"nordvest", "frederiksberg", "copenhagen_v"}:
        return ("Area (Very strong area)", 12)
    if area_text in {"valby", "copenhagen_s", "copenhagen_nv", "copenhagen_sv", "vanlose", "bronshoj"}:
        return ("Area (Acceptable area)", 6)
    if "københavn" in city_text:
        return ("City anchor (Urban fallback)", 2)
    return ("Location unknown", -6)


def _effective_price(row: dict) -> Optional[float]:
    total_monthly = _normalize_number(row.get("total_monthly"))
    if total_monthly is not None:
        return total_monthly
    return _normalize_number(row.get("monthly_rent"))


def _size_contribution(sqm) -> Optional[Tuple[str, int]]:
    sqm = _normalize_number(sqm)
    if sqm is None:
        return None
    if sqm < 20:
        return ("Micro-unit (<20 m², missing price)", -15)
    if sqm < 30:
        return ("Size (20-29 m²)", -4)
    if sqm <= 60:
        return ("Size (30-60 m²)", 5)
    return ("Size (>60 m²)", 10)


def _price_contribution(row: dict) -> Optional[Tuple[str, int]]:
    total_monthly = _normalize_number(row.get("total_monthly"))
    if total_monthly is not None:
        if total_monthly <= 8500:
            return ("Price (≤ 8,500)", 15)
        if total_monthly <= 9500:
            return ("Price (≤ 9,500)", 10)
        if total_monthly <= 10000:
            return ("Price (≤ 10,000)", 5)
        if total_monthly <= 11000:
            return ("Price (10,001-11,000)", -5)
        return ("Price (>11,000)", -15)

    rent = _normalize_number(row.get("monthly_rent"))
    if rent is not None:
        if rent <= 8500:
            return ("Price (Rent fallback ≤ 8,500)", 15)
        if rent <= 9500:
            return ("Price (Rent fallback ≤ 9,500)", 10)
        if rent <= 10000:
            return ("Price (Rent fallback ≤ 10,000)", 5)
        if rent <= 11000:
            return ("Price (Rent fallback 10,001-11,000)", -5)
        return ("Price (Rent fallback >11,000)", -15)
    return None


def _move_in_price_contribution(value) -> Optional[Tuple[str, int]]:
    move_in_price = _normalize_number(value)
    if move_in_price is None:
        return None
    if move_in_price <= 30000:
        return ("Low move-in price", 3)
    if move_in_price <= 40000:
        return ("Typical move-in price", 0)
    if move_in_price <= 45000:
        return ("High move-in price", -3)
    return ("Very high move-in price", -6)


def _shared_living_contribution(row: dict) -> Optional[Tuple[str, int]]:
    housing_type = _safe_text(row.get("housing_type")).lower()
    if housing_type == "værelse":
        return ("Room / shared living", -18)
    return None


def _score_move_in_delta(delta_days: int) -> Optional[Tuple[str, int]]:
    if delta_days < 0:
        return ("Move-in (Already available)", 10)
    if delta_days <= 14:
        return ("Move-in (Within 14 days)", 7)
    if delta_days <= 30:
        return ("Move-in (Within 30 days)", 4)
    return None


def _available_from_contribution(value: Optional[str]) -> Optional[Tuple[str, int]]:
    normalized = _safe_text(value).lower()
    if not normalized:
        return None
    if normalized in {"snarest muligt", "as soon as possible", "immediately", "immediate", "now", "nu", "ledig nu"}:
        return ("Move-in (ASAP)", 10)

    numeric_match = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", normalized)
    if numeric_match:
        day = int(numeric_match.group(1))
        month = int(numeric_match.group(2))
        year = int(numeric_match.group(3))
        try:
            move_in_date = date(year, month, day)
        except ValueError:
            return None

        delta_days = (move_in_date - date.today()).days
        return _score_move_in_delta(delta_days)

    match = re.search(r"(\d{1,2})\.\s*([a-zæøå]+)\s+(\d{4})", normalized)
    if not match:
        return None

    day = int(match.group(1))
    month_name = match.group(2)
    year = int(match.group(3))
    month = MONTH_MAP.get(month_name)
    if month is None:
        return None

    try:
        move_in_date = date(year, month, day)
    except ValueError:
        return None

    delta_days = (move_in_date - date.today()).days
    return _score_move_in_delta(delta_days)


def score_available_from(value: Optional[str]) -> int:
    contribution = _available_from_contribution(value)
    return contribution[1] if contribution else 0


def explain_score(row: dict) -> list[tuple[str, int]]:
    contributions: list[tuple[str, int]] = []
    area = _safe_text(row.get("area")).lower()
    city = _safe_text(row.get("city")).lower()

    area_contribution = _area_contribution(area, city)
    if area_contribution:
        contributions.append(area_contribution)

    sqm = _normalize_number(row.get("sqm"))
    effective_price = _effective_price(row)
    if sqm is not None and sqm < 20:
        if effective_price is None:
            size_contribution = ("Micro-unit (<20 m², missing price)", -15)
        elif effective_price <= 8500:
            size_contribution = ("Micro-unit (<20 m², affordable)", -6)
        elif effective_price <= 9500:
            size_contribution = ("Micro-unit (<20 m², mid-price)", -10)
        else:
            size_contribution = ("Micro-unit (<20 m², expensive)", -22)
    else:
        size_contribution = _size_contribution(row.get("sqm"))
    if size_contribution:
        contributions.append(size_contribution)
    if sqm is not None and sqm < 15:
        contributions.append(("Extreme micro-unit (<15 m²)", -8))

    price_contribution = _price_contribution(row)
    if price_contribution:
        contributions.append(price_contribution)

    move_in_price_contribution = _move_in_price_contribution(row.get("move_in_price"))
    if move_in_price_contribution:
        contributions.append(move_in_price_contribution)

    shared_living_contribution = _shared_living_contribution(row)
    if shared_living_contribution:
        contributions.append(shared_living_contribution)

    available_from_contribution = _available_from_contribution(row.get("available_from"))
    if available_from_contribution:
        contributions.append(available_from_contribution)

    lease_type = _safe_text(row.get("lease_type")).lower()
    if "unlimited" in lease_type or "ubegrænset" in lease_type:
        contributions.append(("Lease (Unlimited)", 6))
    else:
        lease_min_months = _normalize_int_like(row.get("lease_min_months"))
        lease_max_months = _normalize_int_like(row.get("lease_max_months"))
        if (lease_min_months is not None and lease_min_months < 6) or (
            lease_max_months is not None and lease_max_months < 6
        ):
            contributions.append(("Lease (<6 months)", -25))
        elif (lease_min_months is not None and lease_min_months < 12) or (
            lease_max_months is not None and lease_max_months < 12
        ):
            contributions.append(("Lease (6-11 months)", -8))
        elif (lease_min_months is not None and lease_min_months >= 12) or (
            lease_max_months is not None and lease_max_months >= 12
        ):
            contributions.append(("Lease (12+ months)", 3))

    if row.get("student_only") == 1:
        contributions.append(("Student-only", -30))

    if row.get("shareable") == 1:
        contributions.append(("Shareable", -1))

    if row.get("balcony") == 1:
        contributions.append(("Balcony", 2))

    if row.get("dishwasher") == 1:
        contributions.append(("Dishwasher", 2))
    if _normalize_number(row.get("total_monthly")) is None and _normalize_number(row.get("monthly_rent")) is None:
        contributions.append(("Missing price data", -10))

    if _normalize_number(row.get("sqm")) is None:
        contributions.append(("Missing size data", -10))

    return contributions



def score_listing(row):
    return sum(points for _, points in explain_score(row))


def format_score_explanation(row: dict) -> str:
    contributions = explain_score(row)
    if not contributions:
        return "No score contributions.\n\nTotal: 0"

    lines = [
        f"{points:+d} {label}"
        for label, points in contributions
    ]
    total = sum(points for _, points in contributions)
    lines.append("")
    lines.append(f"Total: {total}")
    return "\n".join(lines)


def main():
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM listings")
    rows = cur.fetchall()

    scored = []
    for row in rows:
        row_dict = dict(row)
        scored.append((score_listing(row_dict), row_dict))

    scored.sort(reverse=True, key=lambda item: item[0])

    print("\n=== TOP RANKED LISTINGS ===\n")
    for score, listing in scored[:10]:
        print(f"Score: {score}")
        print(f"Case: {listing.get('case_number')}")
        print(f"Address: {listing.get('address')}, {listing.get('city')}")
        print(f"Rent: {listing.get('monthly_rent')} kr / Size: {listing.get('sqm')} m2")
        print(f"Lease: {listing.get('lease_type')}")
        print("---")

    conn.close()


if __name__ == "__main__":
    main()
