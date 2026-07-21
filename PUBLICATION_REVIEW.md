# Publication Review

This repository is the public portfolio edition of Rental Decision Radar.

## Public Boundary

Excluded from the repository:

- live listing-source implementations
- live messaging integrations
- runtime SQLite databases
- user-generated runtime profile files
- imported real listing text
- logs, backups, browser artifacts, and local machine state

Retained in the repository:

- synthetic example profiles in `profiles/`
- public-safe tests
- public-safe architecture and validation scripts

## Public Validation Expectations

The repository should be presentable when all of the following are true:

- `python -m pip install -e ".[dev]"` succeeds from a clean checkout
- `python -m scripts.demo_offline` succeeds offline
- `python -m scripts.check` succeeds
- no tracked `*.db`, `*.sqlite`, `*.sqlite3`, or `data/profiles/user_*.json` files exist
- README claims match the actual implementation and commands

## Positioning

Present this as a selected implementation of:

- local-first stateful workflow design
- deterministic decision-support scoring
- queue-backed ingestion and review
- SQLite durability and operational validation

Avoid presenting it as a hosted service or as a direct public mirror of a private runtime.
