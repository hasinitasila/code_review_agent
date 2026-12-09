API_SECRET = "sk-live-super-secret-token-98765"


def get_headers():
    return {"Authorization": f"Bearer {API_SECRET}"}


def compute_rule(expr):
    return eval(expr)
