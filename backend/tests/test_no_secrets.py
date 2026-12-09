import logging
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.genai import errors
import httpx
import pytest

from app.config import get_settings
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".cache",
    "dist",
    "dist-ssr",
    "data",
    "__pycache__",
    ".pytest_cache",
    ".tmp_runs",
}
ALLOWED_PLACEHOLDERS = {"your_key_here", "your_api_key", "<your_key>", "placeholder"}

AIZA_PATTERN = re.compile(r"AIza[0-9A-Za-z_-]{35}")
GEMINI_ENV_PATTERN = re.compile(
    r"^GEMINI_API_KEY" + r"[ \t]*=[ \t]*([^#\s\"']+)",
    re.MULTILINE,
)


def _iter_repo_text_files():
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        # Never read .env or .env.* secret files; .env.example is checked.
        if path.name == ".env" or (
            path.name.startswith(".env.") and path.name != ".env.example"
        ):
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        yield path, raw.decode("utf-8", errors="ignore")


def test_repo_contains_no_committed_api_keys() -> None:
    findings: list[str] = []
    for path, content in _iter_repo_text_files():
        rel = path.relative_to(REPO_ROOT)
        if AIZA_PATTERN.search(content):
            findings.append(f"{rel}: matched Google API key pattern")
        for match in GEMINI_ENV_PATTERN.finditer(content):
            value = match.group(1).strip()
            if value and value not in ALLOWED_PLACEHOLDERS:
                findings.append(f"{rel}: non-empty GEMINI_API_KEY assignment")

    assert findings == [], f"Secret hygiene check failed: {findings}"


def test_env_examples_have_placeholders_only() -> None:
    for example in (
        REPO_ROOT / "backend" / ".env.example",
        REPO_ROOT / "frontend" / ".env.example",
    ):
        assert example.exists(), f"Missing {example}"
        content = example.read_text(encoding="utf-8")
        assert not AIZA_PATTERN.search(content)
        for match in GEMINI_ENV_PATTERN.finditer(content):
            assert match.group(1).strip() in ALLOWED_PLACEHOLDERS


def test_fake_api_key_never_leaks_in_responses_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_key = "AIza" + "FakeSecretTestKey0123456789abcdefghi"
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    get_settings.cache_clear()

    fake_genai_client = MagicMock()
    monkeypatch.setattr(
        "app.llm.gemini_client.genai.Client",
        lambda **kwargs: fake_genai_client,
    )

    client = TestClient(app)
    with caplog.at_level(logging.DEBUG):
        # 1. /config/status
        status_resp = client.get("/config/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["key_configured"] is True
        assert fake_key not in status_resp.text

        # 2. /llm/test success
        fake_genai_client.models.generate_content.return_value = SimpleNamespace(
            text="pong"
        )
        ok_resp = client.post("/llm/test", json={"prompt": "ping"})
        assert ok_resp.status_code == 200
        assert fake_key not in ok_resp.text

        # 3. /llm/test 401 APIError echoing fake key
        fake_genai_client.models.generate_content.side_effect = errors.APIError(
            401,
            {
                "error": {
                    "code": 401,
                    "status": "UNAUTHENTICATED",
                    "message": f"API_KEY_INVALID for {fake_key}",
                }
            },
        )
        err_401 = client.post("/llm/test", json={"prompt": "ping"})
        assert err_401.status_code == 401
        assert fake_key not in err_401.text

        # 4. /llm/test 503 APIError echoing fake key
        fake_genai_client.models.generate_content.side_effect = errors.APIError(
            503,
            {
                "error": {
                    "code": 503,
                    "status": "UNAVAILABLE",
                    "message": f"Service busy; key={fake_key}",
                }
            },
        )
        err_503 = client.post("/llm/test", json={"prompt": "ping"})
        assert err_503.status_code == 503
        assert fake_key not in err_503.text

        # 5. /llm/test httpx.HTTPError echoing fake key
        fake_genai_client.models.generate_content.side_effect = httpx.ConnectError(
            f"Connection failed for https://example.test?key={fake_key}"
        )
        err_net = client.post("/llm/test", json={"prompt": "ping"})
        assert err_net.status_code == 503
        assert fake_key not in err_net.text

        # 6. /llm/test unexpected Exception echoing fake key
        fake_genai_client.models.generate_content.side_effect = RuntimeError(
            f"Unexpected failure with {fake_key}"
        )
        err_runtime = client.post("/llm/test", json={"prompt": "ping"})
        assert err_runtime.status_code == 502
        assert fake_key not in err_runtime.text

        # 7. /review degraded/error response when Gemini client fails
        review_resp = client.post(
            "/review",
            json={
                "code": "def add(a, b):\n    return a + b\n",
                "filename": "add.py",
                "language": "python",
                "mode": "code",
            },
        )
        assert review_resp.status_code == 200
        assert fake_key not in review_resp.text

    assert fake_key not in caplog.text
