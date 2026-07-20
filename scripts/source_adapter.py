from __future__ import annotations

from urllib.parse import urlparse


SUPPORTED_LISTING_PATH_TOKENS = {
    "apartment": ("apartment", "listing", "rental"),
    "room": ("room",),
    "house": ("house",),
    "townhouse": ("townhouse",),
}


def derive_listing_type_from_url(url: str) -> str:
    path = urlparse(str(url or "")).path.lower()
    for listing_type, tokens in SUPPORTED_LISTING_PATH_TOKENS.items():
        if any(token in path for token in tokens):
            return listing_type
    return "unknown"


def validate_listing_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and derive_listing_type_from_url(url) != "unknown"


def validate_search_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    path = parsed.path.lower()
    return "search" in path or "rentals" in path


def fetch_listing_text(url: str, page=None) -> str:
    raise RuntimeError(
        "Live listing fetch is intentionally omitted from the public portfolio edition. "
        "Use synthetic text fixtures with scripts.ingest.ingest_text instead."
    )


def discover_listing_urls_paginated(url: str, max_pages: int = 3) -> tuple[list[str], int]:
    raise RuntimeError(
        "Live source discovery is intentionally omitted from the public portfolio edition."
    )
