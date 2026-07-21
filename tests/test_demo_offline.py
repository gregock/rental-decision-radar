from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.demo_offline import EXPECTED_MIN_SCORE, EXPECTED_TOP_CASE, run_demo


def test_offline_demo_produces_reviewable_scored_listing():
    result = run_demo()

    assert result["stored_count"] >= 2
    assert result["top_case"] == EXPECTED_TOP_CASE
    assert result["top_score"] >= EXPECTED_MIN_SCORE
    assert result["review_rows"]
    assert result["review_rows"][0]["case_number"] == EXPECTED_TOP_CASE
    assert result["review_rows"][0]["sqm"] == 45
