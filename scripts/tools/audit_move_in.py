from __future__ import annotations

from scripts.db import get_connection
from scripts.move_in_validation import classify_move_in

def main():
    conn = get_connection()
    conn.row_factory = lambda cursor, row: dict(zip([col[0] for col in cursor.description], row))
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM listings")
    listings = cursor.fetchall()
    conn.close()
    
    if not listings:
        print("No listings found in database.")
        return

    results = []
    stats = {"valid": 0, "suspicious": 0, "invalid": 0}
    reasons = {}

    for listing in listings:
        classification = classify_move_in(listing)
        status = classification["move_in_status"]
        reason = classification["move_in_reason"]
        
        stats[status] += 1
        reasons[reason] = reasons.get(reason, 0) + 1
        
        results.append({
            "case_number": listing["case_number"],
            "move_in_price": listing["move_in_price"],
            "total_monthly": listing["total_monthly"],
            "status": status,
            "reason": reason,
            "expected": classification["move_in_expected"]
        })

    print("\n=== Move-in Price Audit ===")
    print(f"Total listings analyzed: {len(listings)}")
    print("\nSummary by Status:")
    for status, count in stats.items():
        pct = (count / len(listings)) * 100
        print(f"  - {status.upper():10}: {count:4} ({pct:5.1f}%)")

    print("\nSummary by Reason:")
    for reason, count in reasons.items():
        print(f"  - {reason:25}: {count:4}")

    print("\nSamples:")
    for status in ["valid", "suspicious", "invalid"]:
        samples = [r for r in results if r["status"] == status][:3]
        if samples:
            print(f"\n  [{status.upper()}]")
            for s in samples:
                print(f"    Case {s['case_number']}: Price={s['move_in_price']}, Expected={s['expected']}, Reason={s['reason']}")

if __name__ == "__main__":
    main()
