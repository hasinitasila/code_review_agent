def find_record(conn, user_name):
    cur = conn.cursor()
    query = f"SELECT id, email FROM records WHERE name = '{user_name}'"
    cur.execute(query)
    return cur.fetchone()


def save_log(path, text):
    handle = open(path, "a", encoding="utf-8")
    handle.write(text + "\n")
    return True
