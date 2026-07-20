# Rental Decision Radar

Public-safe portfolio edition of a local-first rental decision-support radar.

This project models the workflow behind finding, scoring, and reviewing housing opportunities when listings move quickly and decisions need to be made with incomplete information.

The original private system was built for local Copenhagen rental search. This public edition removes real listings, tokens, databases, operational logs, and machine-specific runtime files while preserving the system design patterns that matter for review.

## What It Shows

- Queue-based ingestion from candidate listing URLs
- SQLite-backed state for listings, queue rows, reviewer profiles, and notification decisions
- Deterministic scoring with explainable ranking
- Notification boundary modeled without a live messaging provider
- Human review before real-world contact decisions
- Audit scripts and regression tests

## System Shape

```text
source adapter -> queue -> parse -> score -> match -> notification boundary -> review
```

The system is intentionally local-first. A database stores durable state, workers process small units of work, and notification logic sits downstream from scoring so alert delivery does not control ingestion.

## Public-Safety Boundary

This repository excludes:

- real listing databases
- imported listing text from live services
- live source adapters
- live messaging adapters
- local launch agents and absolute machine paths
- production logs, backups, and incident artifacts
- private reviewer or profile data

Tests and examples should use synthetic or anonymized data only.

## Core Modules

- `scripts/db.py` defines the SQLite persistence layer.
- `scripts/process_queue.py` processes pending ingestion rows.
- `scripts/source_adapter.py` defines the public placeholder boundary for live listing sources.
- `scripts/parser.py` extracts structured fields from listing text.
- `scripts/rank.py` scores listings and explains score components.
- `scripts/subscriber_matcher.py` applies profile-aware matching.
- `scripts/tools/` contains audit and health-check utilities.

## Status

Portfolio edition in progress.

The goal is to make the architecture and tradeoffs readable without exposing private operational data.
