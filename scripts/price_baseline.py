"""Market price baselines derived from persisted listings.

The baseline is deliberately descriptive: it does not mutate listings or
replace the deterministic ingestion score. It gives subscriber matching a
stable, explainable reference for price quality.
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Any


SQM_BUCKETS = ((0, 20, "under_20"), (20, 30, "20_29"), (30, 60, "30_59"), (60, None, "60_plus"))
MARKET_VALUE_POINTS = {"good_value": 8, "market_price": 0, "above_market": -8, "unknown": 0}


def sqm_bucket(value: Any) -> str:
    try:
        sqm = float(value)
    except (TypeError, ValueError):
        return "unknown"
    for lower, upper, label in SQM_BUCKETS:
        if sqm >= lower and (upper is None or sqm < upper):
            return label
    return "unknown"


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    lower = math.floor(index)
    upper = math.ceil(index)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def _price(row: sqlite3.Row | dict[str, Any]) -> float | None:
    for field in ("total_monthly", "monthly_rent"):
        try:
            value = float(row[field])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            return value
    return None


def build_price_baselines(rows: list[sqlite3.Row | dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        area = str(row.get("area") if isinstance(row, dict) else row["area"] or "").strip().lower()
        bucket = sqm_bucket(row.get("sqm") if isinstance(row, dict) else row["sqm"])
        price = _price(row)
        if area and bucket != "unknown" and price is not None:
            buckets[(area, bucket)].append(price)

    result = []
    for (area, bucket), prices in sorted(buckets.items()):
        result.append({
            "area": area,
            "sqm_bucket": bucket,
            "sample_size": len(prices),
            "median_price": median(prices),
            "p25_price": _percentile(prices, 0.25),
            "p75_price": _percentile(prices, 0.75),
        })
    return result


def load_price_baselines(db_path: str | Path) -> list[dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT area, sqm, total_monthly, monthly_rent FROM listings "
            "WHERE status = 'new' OR status IS NULL"
        ).fetchall()
    finally:
        conn.close()
    return build_price_baselines(rows)


def price_position(price: Any, baseline: dict[str, Any]) -> dict[str, Any]:
    """Return an explainable label for a price against an area baseline."""
    try:
        value = float(price)
        reference = float(baseline["median_price"])
    except (KeyError, TypeError, ValueError):
        return {"label": "unknown", "delta_pct": None}
    if reference <= 0:
        return {"label": "unknown", "delta_pct": None}
    delta_pct = ((value - reference) / reference) * 100
    if delta_pct <= -15:
        label = "good_value"
    elif delta_pct >= 15:
        label = "above_market"
    else:
        label = "market_price"
    return {"label": label, "delta_pct": round(delta_pct, 1)}


def market_value_signal(
    row: sqlite3.Row | dict[str, Any],
    baselines: dict[tuple[str, str], dict[str, Any]],
    *,
    minimum_sample_size: int = 5,
) -> dict[str, Any]:
    """Return a bounded, explainable price adjustment for a listing."""
    area = str(row.get("area") if isinstance(row, dict) else row["area"] or "").strip().lower()
    bucket = sqm_bucket(row.get("sqm") if isinstance(row, dict) else row["sqm"])
    baseline = baselines.get((area, bucket))
    if not baseline or int(baseline.get("sample_size") or 0) < minimum_sample_size:
        return {"label": "unknown", "delta_pct": None, "points": 0, "sample_size": 0}

    price = _price(row)
    position = price_position(price, baseline)
    return {
        **position,
        "points": MARKET_VALUE_POINTS[position["label"]],
        "sample_size": int(baseline["sample_size"]),
    }
