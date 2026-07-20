try:
    from db import get_connection
    from rank import score_listing
except ModuleNotFoundError:
    from scripts.db import get_connection
    from scripts.rank import score_listing


def main():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM listings")
    rows = cursor.fetchall()

    if not rows:
        print("No listings found.")
        conn.close()
        return

    columns = [col[0] for col in cursor.description]

    processed = 0
    updated = 0
    errors = 0

    updates = []

    for row in rows:
        row_dict = dict(zip(columns, row))
        processed += 1

        try:
            new_score = score_listing(row_dict)
            old_score = row_dict.get("score")

            if new_score != old_score:
                updates.append((new_score, row_dict.get("case_number")))
                updated += 1

        except Exception:
            errors += 1
            continue

    if updates:
        cursor.executemany(
            "UPDATE listings SET score = ? WHERE case_number = ?",
            updates
        )
        conn.commit()

    conn.close()

    print(f"Processed {processed} listings")
    print(f"Updated scores: {updated}")
    if errors:
        print(f"Errors: {errors}")


if __name__ == "__main__":
    main()
