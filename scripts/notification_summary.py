from __future__ import annotations


def _compact_text(value) -> str:
    text = str(value or "").strip()
    return text if text else "?"


def _format_int(value) -> str:
    try:
        return f"{int(float(value)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "?"


def build_reason_lines(match: dict) -> list[str]:
    reasons: list[str] = []
    for label, points in match.get("adjustments", [])[:3]:
        sign = "+" if points > 0 else ""
        reasons.append(f"{label} ({sign}{points})")

    if not reasons:
        area = _compact_text(match.get("area"))
        city = _compact_text(match.get("city"))
        total_monthly = _format_int(match.get("total_monthly"))
        sqm = _format_int(match.get("sqm"))
        if area != "?":
            reasons.append(f"Area: {area}")
        elif city != "?":
            reasons.append(f"City: {city}")
        reasons.append(f"Price: {total_monthly} DKK")
        reasons.append(f"Size: {sqm} m2")

    return reasons[:3]
