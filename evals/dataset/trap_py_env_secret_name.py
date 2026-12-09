import os

API_KEY_ENV_VAR = "GEMINI_API_KEY"


def has_api_key():
    return bool(os.getenv(API_KEY_ENV_VAR, "").strip())
