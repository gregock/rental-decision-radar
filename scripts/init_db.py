import sys
from pathlib import Path

# Add the root directory to sys.path to allow importing from scripts.db
BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

from scripts.db import create_table, DB_PATH


def main() -> None:
    print(f"Initializing database at: {DB_PATH}")
    create_table()
    print("Database initialization complete.")


if __name__ == "__main__":
    main()
