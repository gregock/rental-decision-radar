from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run(command: list[str], *, extra_env: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        env=env,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def _assert_public_boundary() -> None:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    tracked = set(result.stdout.splitlines())
    forbidden = [
        path
        for path in tracked
        if path.endswith((".db", ".sqlite", ".sqlite3"))
        or path.startswith("data/profiles/user_")
    ]
    if forbidden:
        print("public_boundary status=failed")
        for path in forbidden:
            print(path)
        raise SystemExit(1)
    print("public_boundary status=ok")


def main() -> int:
    print("check: pytest")
    _run([sys.executable, "-m", "pytest", "-q"])

    print("check: offline demo")
    _run([sys.executable, "-m", "scripts.demo_offline"])

    with tempfile.TemporaryDirectory(prefix="rdr-check-") as tmpdir:
        db_path = Path(tmpdir) / "check.db"
        env = {
            "HOUSING_DATA_DIR": tmpdir,
            "HOUSING_DB_PATH": str(db_path),
        }
        print("check: clean database init")
        _run([sys.executable, "-m", "scripts.init_db"], extra_env=env)
        print("check: database integrity")
        _run(
            [
                sys.executable,
                "-m",
                "scripts.tools.db_integrity_check",
                "--db-path",
                str(db_path),
                "--full",
            ],
            extra_env=env,
        )

    print("check: public boundary")
    _assert_public_boundary()
    print("check: public docs")
    _run([sys.executable, "-m", "scripts.validate_public_docs"])
    print("check: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
