from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import notification_summary, subscriber_matcher


def _create_listings_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE listings (
            case_number TEXT,
            status TEXT,
            url TEXT,
            housing_type TEXT,
            area TEXT,
            sqm INTEGER,
            total_monthly INTEGER,
            monthly_rent INTEGER,
            move_in_price INTEGER,
            student_only INTEGER,
            score INTEGER,
            created_at TEXT
        )
        """
    )
    rows = [
        ("good", 8000),
        ("market", 10000),
        ("above", 12000),
    ]
    conn.executemany(
        """
        INSERT INTO listings (
            case_number, status, url, housing_type, area, sqm, total_monthly,
            monthly_rent, move_in_price, student_only, score, created_at
        ) VALUES (?, 'new', ?, 'apartment', 'valby', 45, ?, NULL, 30000, 0, 20, '2026-07-13T15:00:00+00:00')
        """,
        [(case, f"https://example.com/{case}", price) for case, price in rows],
    )
    conn.commit()
    conn.close()


def _profile() -> dict:
    return {
        "profile_id": "user_1",
        "notification": {
            "allowed_housing_types": ["apartment"],
            "max_price": 20000,
            "max_move_in": 60000,
            "min_score": 1,
            "min_sqm": 25,
            "include_student_only": False,
        },
        "preferences": {
            "areas": {"include": [], "exclude": []},
            "amenities": {},
            "floor": {"min": None, "max": None},
            "rooms": {"min": None, "max": None},
            "availability": "any",
            "lease": {"min": None, "max": None, "unlimited": False},
        },
    }


def test_market_value_adjustment_orders_matching_listings(tmp_path, monkeypatch):
    db_path = tmp_path / "market-score.db"
    _create_listings_db(db_path)
    baseline = {
        "area": "valby",
        "sqm_bucket": "30_59",
        "sample_size": 10,
        "median_price": 10000,
    }

    monkeypatch.setattr(subscriber_matcher, "get_profile_for_subscriber", lambda _id: _profile())
    monkeypatch.setattr(subscriber_matcher, "load_price_baselines", lambda _path: [baseline])

    matches = subscriber_matcher.select_matches_for_subscriber(
        {"id": 1, "notification_started_at": "2026-07-13T14:00:00+00:00"},
        db_path=db_path,
    )

    assert [match["case_number"] for match in matches] == ["good", "market", "above"]
    assert [match["final_match_score"] for match in matches] == [28, 20, 12]
    assert matches[0]["market_price_label"] == "good_value"
    assert matches[2]["market_price_label"] == "above_market"
    assert "Good market value" in matches[0]["adjustments"][0][0]
    assert "Above market price" in matches[2]["adjustments"][0][0]


def test_market_value_adjustment_is_visible_in_notification_reason():
    lines = notification_summary.build_reason_lines(
        {"adjustments": [("Good market value (-20.0% vs area/size median)", 8)]}
    )

    assert lines == ["Good market value (-20.0% vs area/size median) (+8)"]
