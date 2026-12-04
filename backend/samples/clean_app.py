from dataclasses import dataclass
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class UserSummary:
    """Public summary of a stored user account."""

    user_id: int
    username: str
    active: bool


def fetch_user_by_username(
    conn: sqlite3.Connection,
    username: str,
) -> UserSummary | None:
    """Look up a single user safely using a parameterized query."""
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username, active FROM users WHERE username = ?",
        (username,),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    return UserSummary(user_id=row[0], username=row[1], active=bool(row[2]))


def filter_allowed_ids(item_ids: list[int], blocked_ids: list[int]) -> list[int]:
    """Filter out blocked IDs in linear time using a set lookup."""
    blocked_set = set(blocked_ids)
    return [item_id for item_id in item_ids if item_id not in blocked_set]


def read_text_safely(file_path: Path) -> str | None:
    """Read UTF-8 text from disk, returning None if the file does not exist."""
    try:
        with file_path.open("r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None
