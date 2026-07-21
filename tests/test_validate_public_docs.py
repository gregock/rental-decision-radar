from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts import validate_public_docs


REPO_ROOT = Path(__file__).resolve().parents[1]


def _init_tracked_markdown_repo(tmp_path: Path, markdown_content: str) -> tuple[Path, Path]:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    subprocess.run(["git", "init"], cwd=repo_root, check=True, capture_output=True, text=True)
    readme_path = repo_root / "README.md"
    readme_path.write_text(markdown_content, encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_root, check=True, capture_output=True, text=True)
    return repo_root, readme_path


def test_repository_docs_pass():
    assert validate_public_docs.validate_repository_docs(REPO_ROOT) == []


def test_valid_relative_markdown_file_link_passes(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Guide](docs/guide.md)\n")
    docs_dir = repo_root / "docs"
    docs_dir.mkdir()
    (docs_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert errors == []


def test_valid_relative_directory_link_passes(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Profiles](profiles/)\n")
    (repo_root / "profiles").mkdir()

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert errors == []


def test_broken_relative_link_fails(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Missing](docs/missing.md)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert len(errors) == 1
    assert errors[0].reason == "target does not exist"


def test_unix_local_path_fails(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Local](/Users/example/project/file.md)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert len(errors) == 1
    assert errors[0].reason == "local filesystem path is not portable"


def test_file_uri_fails(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Local](file:///tmp/example.md)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert len(errors) == 1
    assert errors[0].reason == "local filesystem path is not portable"


def test_windows_drive_path_fails(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Local](C:/Users/example/file.md)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert len(errors) == 1
    assert errors[0].reason == "local filesystem path is not portable"


def test_external_https_link_is_ignored(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Docs](https://example.com/docs)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert errors == []


def test_fragment_only_link_is_ignored(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(tmp_path, "[Jump](#full-validation)\n")

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert errors == []


def test_path_like_text_inside_fenced_code_block_is_ignored(tmp_path):
    repo_root, readme_path = _init_tracked_markdown_repo(
        tmp_path,
        "```text\n[not-a-link](/tmp/example/demo.db)\n```\n",
    )

    errors = validate_public_docs.validate_markdown_files(repo_root, [readme_path])

    assert errors == []


def test_cli_succeeds_for_repository():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.validate_public_docs"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "public_docs status=ok" in result.stdout
