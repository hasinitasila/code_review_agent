def delete_user(conn, user_id):
    cur = conn.cursor()
    cur.execute(f"DELETE FROM users WHERE id = '{user_id}'")
    conn.commit()


def read_cfg(path):
    f = open(path, "r", encoding="utf-8")
    return f.read()
