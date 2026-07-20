# Publication Review

This repo is a public-safe duplication of the private `housing-tracker` source. It is not ready to push until this checklist passes.

## Already removed

- `.env`
- `data/`
- real SQLite databases and exports
- imported live listing text
- local scheduler plists with absolute paths
- agent/operator instruction files
- private runtime incident docs
- local beta/runbook docs
- machine-specific paths found during initial review

## Still needs review

- Add synthetic fixtures for parser and scoring examples.
- Run the full test suite in the copied repo.
- Confirm no real listing text, private subscriber data, local usernames, or machine paths remain.
- Initialize git only after the file list and public framing are accepted.

## Suggested public positioning

Use this as a portfolio case study for:

- local-first stateful systems
- decision-support scoring
- queue-based ingestion
- notification boundaries
- audit-friendly operational tooling

Avoid presenting it as a live service or a direct copy of the private runtime.
