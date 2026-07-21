from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_LINK_RE = re.compile(r"(!)?\[([^\]]*)\]\(([^)]+)\)")
WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
FENCE_RE = re.compile(r"^(```|~~~)")
LOCAL_PATH_PREFIXES = ("/Users/", "/home/", "/tmp/")


@dataclass(frozen=True)
class MarkdownLink:
    source_file: Path
    line_number: int
    destination: str
    is_image: bool


@dataclass(frozen=True)
class ValidationError:
    source_file: Path
    line_number: int
    destination: str
    reason: str


def iter_markdown_links(markdown_path: Path) -> list[MarkdownLink]:
    links: list[MarkdownLink] = []
    in_fence = False

    for line_number, line in enumerate(markdown_path.read_text(encoding="utf-8").splitlines(), start=1):
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in MARKDOWN_LINK_RE.finditer(line):
            destination = _normalize_destination(match.group(3))
            if destination:
                links.append(
                    MarkdownLink(
                        source_file=markdown_path,
                        line_number=line_number,
                        destination=destination,
                        is_image=bool(match.group(1)),
                    )
                )

    return links


def _normalize_destination(raw_destination: str) -> str:
    destination = raw_destination.strip()
    if destination.startswith("<") and destination.endswith(">"):
        destination = destination[1:-1].strip()
    if " " in destination:
        destination = destination.split(" ", 1)[0]
    return destination


def _is_ignored_uri(destination: str) -> bool:
    if destination.startswith("#"):
        return True
    split = urlsplit(destination)
    if split.scheme in {"http", "https", "mailto"}:
        return True
    if split.scheme and split.scheme != "file" and not WINDOWS_DRIVE_RE.match(destination):
        return True
    return False


def _is_local_filesystem_path(destination: str) -> bool:
    if destination.startswith("file://"):
        return True
    if destination.startswith(LOCAL_PATH_PREFIXES):
        return True
    return bool(WINDOWS_DRIVE_RE.match(destination))


def _resolve_target(markdown_path: Path, destination: str) -> Path:
    clean_destination = destination.split("#", 1)[0].split("?", 1)[0]
    return (markdown_path.parent / clean_destination).resolve()


def validate_markdown_files(repo_root: Path, markdown_files: list[Path]) -> list[ValidationError]:
    errors: list[ValidationError] = []
    repo_root = repo_root.resolve()

    for markdown_path in markdown_files:
        for link in iter_markdown_links(markdown_path):
            destination = link.destination
            if _is_ignored_uri(destination):
                continue
            if _is_local_filesystem_path(destination):
                errors.append(
                    ValidationError(
                        source_file=link.source_file,
                        line_number=link.line_number,
                        destination=destination,
                        reason="local filesystem path is not portable",
                    )
                )
                continue

            target = _resolve_target(link.source_file, destination)
            try:
                target.relative_to(repo_root)
            except ValueError:
                errors.append(
                    ValidationError(
                        source_file=link.source_file,
                        line_number=link.line_number,
                        destination=destination,
                        reason="resolved target escapes the repository",
                    )
                )
                continue

            if not target.exists():
                errors.append(
                    ValidationError(
                        source_file=link.source_file,
                        line_number=link.line_number,
                        destination=destination,
                        reason="target does not exist",
                    )
                )

    return errors


def get_tracked_markdown_files(repo_root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--", "*.md"],
        cwd=repo_root,
        text=True,
        capture_output=True,
        check=True,
    )
    return [repo_root / path for path in result.stdout.splitlines() if path]


def validate_repository_docs(repo_root: Path = REPO_ROOT) -> list[ValidationError]:
    return validate_markdown_files(repo_root, get_tracked_markdown_files(repo_root))


def main() -> int:
    errors = validate_repository_docs()
    if errors:
        print("public_docs status=failed")
        for error in errors:
            relative_path = error.source_file.resolve().relative_to(REPO_ROOT)
            print(
                f"{relative_path}:{error.line_number}: {error.reason}: {error.destination}"
            )
        return 1

    markdown_files = get_tracked_markdown_files(REPO_ROOT)
    print(f"public_docs status=ok files={len(markdown_files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
