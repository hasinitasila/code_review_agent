def find_user(conn, username):
    cur = conn.cursor()
    query = f"SELECT id, email FROM users WHERE username = '{username}'"
    cur.execute(query)
    return cur.fetchone()
