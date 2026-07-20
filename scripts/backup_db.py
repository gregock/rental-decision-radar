from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SOURCE_DB = DATA_DIR / "listings.db"
BACKUP_DIR = DATA_DIR / "backups"
RETENTION_COUNT = 20


def list_backups() -> list[Path]:
    return sorted(BACKUP_DIR.glob("listings_*.db"), key=lambda path: path.name, reverse=True)


def get_latest_backup() -> Path | None:
    backups = list_backups()
    return backups[0] if backups else None


def prune_old_backups() -> list[Path]:
    backups = list_backups()
    old_backups = backups[RETENTION_COUNT:]
    for old_backup in old_backups:
        old_backup.unlink()
    return old_backups


def create_backup() -> Path:
    if not SOURCE_DB.exists():
        raise FileNotFoundError(f"Source database not found: {SOURCE_DB}")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"listings_{timestamp}.db"

    if backup_path.exists():
        raise FileExistsError(f"Backup file already exists: {backup_path}")

    shutil.copy2(SOURCE_DB, backup_path)
    prune_old_backups()
    return backup_path


def main() -> int:
    try:
        backup_path = create_backup()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"Backup created: {backup_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
