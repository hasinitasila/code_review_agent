import sqlite3


def get_user(conn: sqlite3.Connection, username: str) -> tuple | None:
    cursor = conn.cursor()
    query = f"SELECT id, role FROM users WHERE username = '{username}'"
    cursor.execute(query)
    return cursor.fetchone()
