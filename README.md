# Rental Decision Radar

Rental Decision Radar is a public portfolio edition of a local-first decision-support system for screening rental opportunities when listings move quickly, data is incomplete, and human review still matters.

This repository demonstrates the implementation mechanics rather than a live service: ingestion boundaries, SQLite-backed state, parsing, deterministic scoring, profile-aware filtering, queue processing, audit utilities, and an offline demo that exercises the real path end to end.

## Problem

Rental search is operationally noisy:

- listings appear and disappear quickly;
- listing quality varies;
- important details are buried in semi-structured text;
- decisions need to be made consistently under time pressure;
- contact decisions should remain auditable and human-reviewed.

This project models that workflow as a durable local system instead of an ad hoc spreadsheet or a fragile browser-only process.

## What This Repository Implements

- URL queueing for candidate listings
- parsing of synthetic listing text into structured fields
- SQLite persistence for listings and queue state
- deterministic scoring with explainable components
- profile-aware matching and notification selection rules
- audit and integrity utilities for public-safe validation
- a deterministic offline demo using synthetic data only

## End-to-End Workflow

```text
source adapter -> ingest queue -> parse -> persist -> score -> match -> review/output
```

Component summary:

- `scripts/source_adapter.py`
  Public boundary for live sources. Live discovery and fetch are intentionally omitted.
- `scripts/ingest.py`
  Converts listing text into persisted listings.
- `scripts/parser.py`
  Extracts structured rental fields from semi-structured text.
- `scripts/db.py`
  Defines SQLite schema creation and persistence helpers.
- `scripts/rank.py`
  Applies deterministic, explainable scoring.
- `scripts/subscriber_matcher.py`
  Applies review profile rules after scoring.
- `scripts/tools/export_top_listings.py`
  Produces review-ready listing output.
- `scripts/demo_offline.py`
  Runs the public deterministic offline workflow.
- `scripts/check.py`
  Canonical full validation command for contributors and CI.

## Scoring, State, and Auditability

Scoring is deterministic and explainable. The score is built from labeled contributions such as area quality, monthly cost, move-in price, lease duration, and amenity signals. The code favors stable rule-based decisions over opaque model output.

State is durable in SQLite. Queue rows and listings are stored separately so ingestion, parsing, and review can fail independently without losing operational traceability.

Human review remains downstream from scoring. This repository models recommendation and selection, not autonomous outreach.

## Public / Private Boundary

This public edition intentionally excludes:

- live listing-source adapters
- live messaging or notification providers
- private runtime databases
- user-specific generated runtime profiles
- imported real listing text
- logs, backups, browser artifacts, and machine-specific runtime files

Retained checked-in profiles in [profiles/](profiles/) are synthetic example configurations for validation and demonstration only.

## Installation

Supported Python: `3.10+`

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Offline Demo

Run:

```bash
python -m scripts.demo_offline
```

What it does:

- creates a temporary runtime directory and SQLite database;
- ingests synthetic rental listings;
- parses and persists them;
- computes deterministic scores;
- runs the real review/output selection path;
- exits non-zero if the expected scored candidate is not produced.

Example output:

```text
Offline demo: ok
Temporary DB: /tmp/rdr-demo-.../demo.db
Processed cases: 90001, 90002
Stored listings: 2
Top review candidate: 90001 | score=44 | area=valby | total_monthly=9000 DKK | sqm=45 m2
```

## Full Validation

Canonical command:

```bash
python -m scripts.check
```

It runs:

- the full pytest suite;
- the deterministic offline demo;
- clean SQLite initialization in a temporary location;
- SQLite integrity validation;
- a public-boundary check that rejects tracked runtime databases and tracked user-specific runtime profiles.
- portable, resolvable internal Markdown link validation for tracked documentation files.

## Command Conventions

This repository standardizes public documentation on module-style execution from the repository root:

```bash
python -m scripts.demo_offline
python -m scripts.check
python -m scripts.init_db
python -m scripts.tools.export_top_listings --limit 5
python -m scripts.tools.audit_profile_consistency
```

The export tool also works directly as:

```bash
python scripts/tools/export_top_listings.py --limit 5
```

## My Role

I designed and built the workflow, persistent state model, parser, deterministic scoring logic, review path, tests, and operational validation approach represented in this repository.

## AI-Assisted Development

I use AI as a development tool for architecture exploration, implementation acceleration, debugging, testing, documentation, and iteration. I remain responsible for the requirements, system design, public-safety boundaries, validation strategy, and accepting or rejecting generated changes.

## Omitted From The Public Edition

The public edition is intentionally not a live rental-search product. It does not include the source-specific acquisition code, private runtime state, or any production contact flow. The portfolio value here is the stateful decision-support system design and its validation discipline.

## License

This repository is available for portfolio review and professional evaluation under the [Portfolio Evaluation License](LICENSE). It is not open source and may not be used in production, redistributed, or incorporated into another project without prior written permission.
