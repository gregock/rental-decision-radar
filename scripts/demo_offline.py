from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path


SYNTHETIC_LISTINGS = [
    {
        "url": "https://example.com/apartment/demo-90001",
        "raw_text": """
HjemLejligheder
2 værelses lejlighed på 45 m²
Examplevej 10, 2500 København, Valby
3 timer siden
Detaljer om bolig
Boligtype
Lejlighed
Sagsnr.
90001
Størrelse
45 m²
Værelser
2
Ledig fra
Snarest muligt
Månedlig leje
8.500 kr
Månedlig aconto
500 kr
Indflytningspris
30.000 kr
Altan/terrasse
Ja
Opvaskemaskine
Ja
Lejeperiode
Ubegrænset
Fri kontakt
""".strip(),
    },
    {
        "url": "https://example.com/room/demo-90002",
        "raw_text": """
HjemLejligheder
1 værelses værelse på 16 m²
Examplevej 99, 2400 København NV
2 dage siden
Detaljer om bolig
Boligtype
Værelse
Sagsnr.
90002
Størrelse
16 m²
Værelser
1
Ledig fra
1. december 2026
Månedlig leje
9.800 kr
Månedlig aconto
600 kr
Indflytningspris
45.000 kr
Lejeperiode
6 måneder
""".strip(),
    },
]

EXPECTED_TOP_CASE = "90001"
EXPECTED_MIN_SCORE = 25


def _configure_temp_runtime(base_dir: Path) -> Path:
    db_path = base_dir / "demo.db"
    os.environ["HOUSING_DATA_DIR"] = str(base_dir)
    os.environ["HOUSING_DB_PATH"] = str(db_path)
    return db_path


def run_demo() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="rdr-demo-") as tmpdir:
        runtime_dir = Path(tmpdir)
        db_path = _configure_temp_runtime(runtime_dir)

        import scripts.db as db_module
        from scripts.ingest import ingest_text
        from scripts.tools.export_top_listings import get_top_listings

        db_module.DB_PATH = db_path
        db_module.create_table()

        conn = db_module.get_connection()
        try:
            conn.row_factory = sqlite3.Row
            summaries = []
            for fixture in SYNTHETIC_LISTINGS:
                with contextlib.redirect_stdout(io.StringIO()):
                    summaries.append(
                        ingest_text(fixture["raw_text"], url=fixture["url"], conn=conn)
                    )

            stored_rows = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT case_number, housing_type, area, sqm, total_monthly, move_in_price,
                           score, status, url
                    FROM listings
                    ORDER BY case_number ASC
                    """
                ).fetchall()
            ]
        finally:
            conn.close()

        review_rows = get_top_listings(limit=5, db_path=db_path)
        if not review_rows:
            raise RuntimeError("offline demo produced no reviewable scored listings")

        top = review_rows[0]
        if top.get("case_number") != EXPECTED_TOP_CASE:
            raise RuntimeError(
                f"offline demo top case mismatch: expected {EXPECTED_TOP_CASE}, got {top.get('case_number')}"
            )
        if int(top.get("score") or 0) < EXPECTED_MIN_SCORE:
            raise RuntimeError(
                f"offline demo top score below expectation: expected >= {EXPECTED_MIN_SCORE}, got {top.get('score')}"
            )

        return {
            "runtime_dir": str(runtime_dir),
            "db_path": str(db_path),
            "processed_cases": [
                case
                for summary in summaries
                for case in summary.get("case_numbers", [])
            ],
            "stored_count": len(stored_rows),
            "stored_rows": stored_rows,
            "review_rows": review_rows,
            "top_case": top.get("case_number"),
            "top_score": int(top.get("score") or 0),
        }


def _format_report(result: dict[str, object]) -> str:
    review_rows = result["review_rows"]
    top = review_rows[0]
    return "\n".join(
        [
            "Offline demo: ok",
            f"Temporary DB: {result['db_path']}",
            f"Processed cases: {', '.join(result['processed_cases'])}",
            f"Stored listings: {result['stored_count']}",
            (
                "Top review candidate: "
                f"{top['case_number']} | score={top['score']} | area={top.get('area')} "
                f"| total_monthly={top.get('total_monthly')} DKK | sqm={top.get('sqm')} m2"
            ),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a deterministic offline Rental Decision Radar demo.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable output.")
    args = parser.parse_args(argv)

    try:
        result = run_demo()
    except Exception as exc:
        print(f"offline_demo status=failed error={exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(_format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
