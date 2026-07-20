from __future__ import annotations
from typing import Optional

def _to_int(value) -> Optional[int]:
    if value is None:
        return None
    try:
        if isinstance(value, str):
            value = value.replace(".", "").replace(",", "").strip()
        return int(float(value))
    except (ValueError, TypeError):
        return None

def compute_expected_move_in(listing: dict) -> Optional[int]:
    """
    Computes expected move-in = deposit + prepaid_rent + monthly_rent + aconto.
    Treats missing components as 0 only if at least one component is present.
    """
    deposit = _to_int(listing.get("deposit"))
    prepaid = _to_int(listing.get("prepaid_rent"))
    monthly = _to_int(listing.get("monthly_rent"))
    aconto = _to_int(listing.get("aconto"))
    
    # If all are missing, we can't compute it
    if all(v is None for v in [deposit, prepaid, monthly, aconto]):
        return None
        
    return (deposit or 0) + (prepaid or 0) + (monthly or 0) + (aconto or 0)

def classify_move_in(listing: dict) -> dict:
    """
    Classifies the move_in_price of a listing without modifying it.
    Returns:
        {
            "move_in_status": "valid" | "suspicious" | "invalid",
            "move_in_expected": int | None,
            "move_in_reason": str
        }
    """
    move_in_price = _to_int(listing.get("move_in_price"))
    total_monthly = _to_int(listing.get("total_monthly"))
    expected = compute_expected_move_in(listing)
    
    # 1. Missing
    if move_in_price is None or move_in_price == 0:
        return {
            "move_in_status": "suspicious",
            "move_in_expected": expected,
            "move_in_reason": "missing"
        }
        
    # 2. Extreme Outlier
    # Relative to total monthly rent if available
    if total_monthly and total_monthly > 0:
        if move_in_price > max(200000, total_monthly * 20):
            return {
                "move_in_status": "invalid",
                "move_in_expected": expected,
                "move_in_reason": "extreme_outlier"
            }
            
    # 3. Matches Components
    if expected is not None and expected > 0:
        diff = abs(move_in_price - expected)
        # Small tolerance for rounding or small fees (e.g. 500 DKK)
        if diff <= 500:
            return {
                "move_in_status": "valid",
                "move_in_expected": expected,
                "move_in_reason": "matches_components"
            }
        
        # 4. Component Mismatch (Moderate)
        # If the difference is significant but not "extreme outlier" territory
        if diff > 500:
            return {
                "move_in_status": "suspicious",
                "move_in_expected": expected,
                "move_in_reason": "component_mismatch"
            }
            
    # 5. Positive but insufficient components to verify
    return {
        "move_in_status": "suspicious",
        "move_in_expected": expected,
        "move_in_reason": "insufficient_components"
    }
