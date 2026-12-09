"""Open connections to QueryPilot's local SQLite database."""

import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "querypilot.db"


def connect_db(db_path: Path = DATABASE_PATH, *, read_only: bool = False):
    """Open a connection with foreign key checks enabled."""
    if read_only:
        connection = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    else:
        connection = sqlite3.connect(db_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
