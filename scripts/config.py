from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _nonempty_env(name: str) -> str | None:
    raw = str(os.environ.get(name) or "").strip()
    return raw or None


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_project_env(*, override: bool = False) -> None:
    try:
        from dotenv import load_dotenv
    except ModuleNotFoundError:
        return

    root = project_root()
    load_dotenv(root / ".env", override=override)
    load_dotenv(root / ".env.local", override=override)


def data_dir() -> Path:
    explicit = _nonempty_env("HOUSING_DATA_DIR")
    if explicit:
        return Path(explicit)
    return project_root() / "data"


def logs_dir() -> Path:
    explicit = _nonempty_env("LOG_DIR")
    if explicit:
        return Path(explicit)
    return data_dir() / "logs"


def db_path() -> Path:
    explicit = _nonempty_env("HOUSING_DB_PATH")
    if explicit:
        return Path(explicit)
    return data_dir() / "listings.db"


def profiles_dir() -> Path:
    explicit = _nonempty_env("HOUSING_PROFILES_DIR")
    if explicit:
        return Path(explicit)
    return project_root() / "profiles"


def subscriber_profiles_path() -> Path:
    return data_dir() / "subscriber_profiles.json"


def contact_endpoint_id() -> str:
    return str(os.environ.get("CONTACT_ENDPOINT_ID") or "").strip()
