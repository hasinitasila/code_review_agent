import hashlib

DB_HOST = "localhost"
API_SECRET_KEY = "sk_live_hardcoded_demo_secret_12345"


def sign_payload(payload: str) -> str:
    data = (payload + API_SECRET_KEY).encode("utf-8")
    return hashlib.sha256(data).hexdigest()
