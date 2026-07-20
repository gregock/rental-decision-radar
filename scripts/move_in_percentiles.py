from __future__ import annotations
import pandas as pd
import numpy as np
from typing import Optional

try:
    from move_in_validation import classify_move_in
except ImportError:
    from scripts.move_in_validation import classify_move_in

def get_percentile_suggestions(
    listings_df: pd.DataFrame,
    housing_group: str = "apartment", # "apartment" or "room"
    min_rent: int = 0,
    max_rent: int = 100000
) -> dict:
    """
    Computes move-in percentile suggestions based on validated data.
    """
    if listings_df.empty:
        return {"sample_size": 0, "p50": 0, "p80": 0, "p90": 0}

    # 1. Filter by housing group
    if housing_group == "room":
        df = listings_df[listings_df["housing_type"].str.lower().isin(["værelse", "room", "v\u00e6relse"])]
    else:
        # Apartment-like: Lejlighed, Hus, Rækkehus, etc.
        # If housing_type is empty/None, we skip it for safety? 
        # Actually, let's include everything that isn't a room for "apartment"
        df = listings_df[~listings_df["housing_type"].str.lower().isin(["værelse", "room", "v\u00e6relse"])]

    # 2. Filter by rent range
    if "total_monthly" in df.columns:
        df = df[(df["total_monthly"] >= min_rent) & (df["total_monthly"] <= max_rent)]
    
    # 3. Apply move-in validation (on the fly)
    valid_move_ins = []
    for _, row in df.iterrows():
        # Convert row to dict for classify_move_in
        listing_dict = row.to_dict()
        classification = classify_move_in(listing_dict)
        
        if classification["move_in_status"] == "valid":
            move_in = listing_dict.get("move_in_price")
            if move_in is not None and move_in > 0:
                valid_move_ins.append(move_in)
    
    sample_size = len(valid_move_ins)
    if sample_size == 0:
        return {"sample_size": 0, "p50": 0, "p80": 0, "p90": 0}
    
    valid_move_ins = sorted(valid_move_ins)
    
    return {
        "sample_size": sample_size,
        "p50": int(np.percentile(valid_move_ins, 50)),
        "p80": int(np.percentile(valid_move_ins, 80)),
        "p90": int(np.percentile(valid_move_ins, 90))
    }
