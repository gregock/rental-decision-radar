from __future__ import annotations

import json
import sqlite3
from typing import Any


DEFAULT_STATE = {
    "subscriber_id": None,
    "state": "not_started",
    "current_step": None,
    "answers_json": "{}",
    "version": 1,
    "started_at": None,
    "updated_at": None,
    "completed_at": None,
    "last_command": None,
}

_UNSET = object()


def ensure_onboarding_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriber_onboarding_state (
            subscriber_id INTEGER PRIMARY KEY,
            state TEXT NOT NULL DEFAULT 'not_started',
            current_step TEXT,
            answers_json TEXT NOT NULL DEFAULT '{}',
            version INTEGER NOT NULL DEFAULT 1,
            started_at TEXT,
            updated_at TEXT,
            completed_at TEXT,
            last_command TEXT,
            FOREIGN KEY (subscriber_id) REFERENCES subscribers(id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_onboarding_state_state ON subscriber_onboarding_state(state)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_onboarding_state_updated_at ON subscriber_onboarding_state(updated_at)"
    )


def _normalize_answers_json(answers: str | dict[str, Any] | None) -> str:
    if answers is None:
        return "{}"
    if isinstance(answers, dict):
        return json.dumps(answers, separators=(",", ":"), ensure_ascii=False)
    if isinstance(answers, str):
        stripped = answers.strip()
        if not stripped:
            return "{}"
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError("answers_json must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ValueError("answers_json must be a JSON object")
        return json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
    raise ValueError("answers_json must be dict, JSON string, or None")


def get_onboarding_state(conn: sqlite3.Connection, subscriber_id: int) -> dict:
    ensure_onboarding_schema(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        """
        SELECT subscriber_id, state, current_step, answers_json, version,
               started_at, updated_at, completed_at, last_command
        FROM subscriber_onboarding_state
        WHERE subscriber_id = ?
        """,
        (subscriber_id,),
    ).fetchone()

    if row is None:
        state = dict(DEFAULT_STATE)
        state["subscriber_id"] = subscriber_id
        return state

    return dict(row)


def upsert_onboarding_state(
    conn: sqlite3.Connection,
    subscriber_id: int,
    *,
    state: str | None | object = _UNSET,
    current_step: str | None | object = _UNSET,
    answers_json: str | dict[str, Any] | None | object = _UNSET,
    version: int | None | object = _UNSET,
    started_at: str | None | object = _UNSET,
    updated_at: str | None | object = _UNSET,
    completed_at: str | None | object = _UNSET,
    last_command: str | None | object = _UNSET,
) -> None:
    ensure_onboarding_schema(conn)

    existing = get_onboarding_state(conn, subscriber_id)

    next_state = existing["state"] if state is _UNSET else state
    next_current_step = existing["current_step"] if current_step is _UNSET else current_step
    if answers_json is _UNSET:
        next_answers_json = existing["answers_json"]
    else:
        next_answers_json = _normalize_answers_json(answers_json)
    next_version = existing["version"] if version is _UNSET else version
    next_started_at = existing["started_at"] if started_at is _UNSET else started_at
    next_updated_at = existing["updated_at"] if updated_at is _UNSET else updated_at
    next_completed_at = existing["completed_at"] if completed_at is _UNSET else completed_at
    next_last_command = existing["last_command"] if last_command is _UNSET else last_command

    conn.execute(
        """
        INSERT INTO subscriber_onboarding_state (
            subscriber_id, state, current_step, answers_json, version,
            started_at, updated_at, completed_at, last_command
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(subscriber_id) DO UPDATE SET
            state = excluded.state,
            current_step = excluded.current_step,
            answers_json = excluded.answers_json,
            version = excluded.version,
            started_at = excluded.started_at,
            updated_at = excluded.updated_at,
            completed_at = excluded.completed_at,
            last_command = excluded.last_command
        """,
        (
            subscriber_id,
            next_state,
            next_current_step,
            next_answers_json,
            next_version,
            next_started_at,
            next_updated_at,
            next_completed_at,
            next_last_command,
        ),
    )


def reset_onboarding_state(conn: sqlite3.Connection, subscriber_id: int) -> None:
    ensure_onboarding_schema(conn)
    conn.execute(
        """
        INSERT INTO subscriber_onboarding_state (
            subscriber_id, state, current_step, answers_json, version,
            started_at, updated_at, completed_at, last_command
        )
        VALUES (?, 'not_started', NULL, '{}', 1, NULL, NULL, NULL, NULL)
        ON CONFLICT(subscriber_id) DO UPDATE SET
            state = 'not_started',
            current_step = NULL,
            answers_json = '{}',
            version = 1,
            started_at = NULL,
            updated_at = NULL,
            completed_at = NULL,
            last_command = NULL
        """,
        (subscriber_id,),
    )
