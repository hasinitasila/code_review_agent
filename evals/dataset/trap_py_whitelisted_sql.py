ALLOWED_TABLES = {"users", "orders"}


def fetch_row(conn, table_name, row_id):
    if table_name not in ALLOWED_TABLES:
        raise ValueError("Unsupported table")
    cur = conn.cursor()
    cur.execute(f"SELECT id, name FROM {table_name} WHERE id = ?", (row_id,))
    return cur.fetchone()
