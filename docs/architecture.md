# Architecture

Rental Decision Radar is a local-first decision-support system.

```text
source adapter -> ingest queue -> parser -> scorer -> matcher -> notification boundary -> human review
```

## Boundaries

The public edition intentionally omits live integrations:

- `scripts/source_adapter.py` is a placeholder for source-specific listing discovery and fetch logic.
- Notification delivery is represented as a boundary, not a live messaging client.
- Tests use synthetic records and temporary SQLite databases.

## Core Decisions

- Queue rows are durable so ingestion and parsing can fail independently.
- Scoring is deterministic and explainable.
- Matching happens after scoring so different reviewer profiles can use the same listing state.
- Human review remains the final step before real-world contact.
