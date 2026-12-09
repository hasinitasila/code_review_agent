from db_users import find_user


def get_user_endpoint(conn, username):
    return find_user(conn, username)
