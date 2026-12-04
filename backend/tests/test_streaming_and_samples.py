import asyncio
import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

from app import main
from app.config import Settings
from app.llm.mock_client import MockLLMClient
from app.review_guard import review_guard

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


async def _asgi_request(
    method: str,
    path: str,
    body: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
    disconnect_after_chunks: int | None = None,
) -> tuple[int, dict[str, str], bytes]:
    req_headers = headers or []
    if body and not any(k.lower() == b"content-type" for k, _ in req_headers):
        req_headers.append((b"content-type", b"application/json"))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": unquote(path),
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": req_headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }

    sent_body = False
    response_done = asyncio.Event()
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        await response_done.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code, resp_headers
        if message["type"] == "http.response.start":
            status_code = message["status"]
            resp_headers = {
                k.decode("latin1").lower(): v.decode("latin1")
                for k, v in message.get("headers", [])
            }
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))
            if disconnect_after_chunks is not None and len(chunks) >= disconnect_after_chunks:
                response_done.set()
            elif not message.get("more_body", False):
                response_done.set()

    await asyncio.wait_for(main.app(scope, receive, send), timeout=15.0)
    return status_code, resp_headers, b"".join(chunks)


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        event_name = ""
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        if event_name and data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


@pytest.fixture(autouse=True)
def _reset_guard_and_fast_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    review_guard.reset()
    fast_cfg = Settings(
        llm_provider="mock",
        max_code_chars=20000,
        max_llm_calls_per_review=10,
        max_chunks_reviewed=6,
        agent_timeout_seconds=30,
        review_timeout_seconds=90,
        review_cooldown_seconds=0.0,
    )
    monkeypatch.setattr(main, "get_settings", lambda: fast_cfg)
    import app.agent.orchestrator as orch

    monkeypatch.setattr(
        orch, "get_llm_client", lambda cfg=None: MockLLMClient(delay_seconds=0.0)
    )
    yield
    review_guard.reset()


def test_stream_matches_non_streaming_review_and_headers() -> None:
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    payload = json.dumps(
        {
            "code": buggy_code,
            "filename": "buggy_app.py",
            "language": "python",
            "mode": "code",
        }
    ).encode("utf-8")

    s_status, s_headers, s_body = asyncio.run(
        _asgi_request("POST", "/review/stream", body=payload)
    )
    assert s_status == 200
    assert "text/event-stream" in s_headers.get("content-type", "")
    assert s_headers.get("cache-control") == "no-cache"
    assert s_headers.get("x-accel-buffering") == "no"

    sse_events = _parse_sse(s_body.decode("utf-8"))
    event_names = [name for name, _ in sse_events]
    assert event_names[0] == "started"
    assert event_names[-2] == "done"
    assert event_names[-1] == "result"
    assert event_names.index("tool_call") < event_names.index("plan") < event_names.index("verify")

    streamed_result = sse_events[-1][1]

    r_status, _, r_body = asyncio.run(_asgi_request("POST", "/review", body=payload))
    assert r_status == 200
    sync_result = json.loads(r_body.decode("utf-8"))

    assert streamed_result["findings"] == sync_result["findings"]
    assert streamed_result["counts_by_severity"] == sync_result["counts_by_severity"]
    assert streamed_result["counts_by_category"] == sync_result["counts_by_category"]
    assert streamed_result["llm_calls_used"] == sync_result["llm_calls_used"]
    assert streamed_result["tools_called"] == sync_result["tools_called"]


def test_stream_invalid_input_returns_4xx_before_streaming() -> None:
    empty_payload = json.dumps({"code": "   ", "mode": "code"}).encode("utf-8")
    status_empty, headers_empty, body_empty = asyncio.run(
        _asgi_request("POST", "/review/stream", body=empty_payload)
    )
    assert 400 <= status_empty < 500
    assert "application/json" in headers_empty.get("content-type", "")
    assert "empty" in json.loads(body_empty.decode("utf-8"))["detail"].lower()

    too_big_payload = json.dumps({"code": "x = 1\n" * 5000, "mode": "code"}).encode("utf-8")
    status_big, headers_big, body_big = asyncio.run(
        _asgi_request("POST", "/review/stream", body=too_big_payload)
    )
    assert status_big == 413
    assert "application/json" in headers_big.get("content-type", "")
    assert "MAX_CODE_CHARS" in json.loads(body_big.decode("utf-8"))["detail"]


def test_concurrent_review_returns_429_and_cooldown_enforced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.dumps({"code": "x = 1\n", "mode": "code"}).encode("utf-8")

    # Simulate an in-flight review holding the guard
    review_guard.acquire(0.0)
    try:
        status_stream, _, body_stream = asyncio.run(
            _asgi_request("POST", "/review/stream", body=payload)
        )
        assert status_stream == 429
        assert "already running" in json.loads(body_stream.decode("utf-8"))["detail"].lower()

        status_sync, _, body_sync = asyncio.run(
            _asgi_request("POST", "/review", body=payload)
        )
        assert status_sync == 429
    finally:
        review_guard.release(record_cooldown=False)

    # Verify cooldown enforcement after a completed review
    cooldown_cfg = Settings(llm_provider="mock", review_cooldown_seconds=5.0)
    monkeypatch.setattr(main, "get_settings", lambda: cooldown_cfg)

    first_status, _, _ = asyncio.run(_asgi_request("POST", "/review", body=payload))
    assert first_status == 200

    second_status, _, second_body = asyncio.run(
        _asgi_request("POST", "/review/stream", body=payload)
    )
    assert second_status == 429
    assert "wait" in json.loads(second_body.decode("utf-8"))["detail"].lower()


def test_stream_errors_emit_error_event_and_close_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _exploding_review(*args, **kwargs):
        raise RuntimeError("Simulated pipeline crash")
        yield  # pragma: no cover

    monkeypatch.setattr(main, "run_review", _exploding_review)
    payload = json.dumps({"code": "x = 1\n", "mode": "code"}).encode("utf-8")

    status, _, body = asyncio.run(
        _asgi_request("POST", "/review/stream", body=payload)
    )
    assert status == 200
    events = _parse_sse(body.decode("utf-8"))
    assert len(events) == 1
    assert events[0][0] == "error"
    assert "Simulated pipeline crash" in events[0][1]["message"]


def test_samples_endpoints_and_path_traversal_guard() -> None:
    list_status, _, list_body = asyncio.run(_asgi_request("GET", "/samples"))
    assert list_status == 200
    items = json.loads(list_body.decode("utf-8"))
    ids = {item["id"] for item in items}
    assert {"buggy_app", "sample_diff", "clean_app"} <= ids
    for item in items:
        assert set(item.keys()) >= {
            "id",
            "display_name",
            "filename",
            "language",
            "mode",
            "description",
        }

    detail_status, _, detail_body = asyncio.run(_asgi_request("GET", "/samples/buggy_app"))
    assert detail_status == 200
    detail = json.loads(detail_body.decode("utf-8"))
    assert detail["id"] == "buggy_app"
    assert "ADMIN_PASSWORD" in detail["content"]

    for bad_path in (
        "/samples/..%2F.env",
        "/samples/..%5C.env",
        "/samples/../.env",
        "/samples/buggy_app/extra",
    ):
        bad_status, _, _ = asyncio.run(_asgi_request("GET", bad_path))
        assert bad_status in (400, 404)

    missing_status, _, _ = asyncio.run(_asgi_request("GET", "/samples/does_not_exist"))
    assert missing_status == 404


def test_client_disconnect_cancels_pipeline_and_releases_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.agent.orchestrator as orch

    monkeypatch.setattr(
        orch, "get_llm_client", lambda cfg=None: MockLLMClient(delay_seconds=0.25)
    )
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    payload = json.dumps(
        {
            "code": buggy_code,
            "filename": "buggy_app.py",
            "language": "python",
            "mode": "code",
        }
    ).encode("utf-8")

    status, _, body = asyncio.run(
        _asgi_request(
            "POST",
            "/review/stream",
            body=payload,
            disconnect_after_chunks=2,
        )
    )
    assert status == 200
    events = _parse_sse(body.decode("utf-8"))
    assert not any(name == "result" for name, _ in events)

    # Give worker thread a moment to observe cancel_event and release review_guard
    import time

    for _ in range(20):
        try:
            review_guard.acquire(0.0)
            review_guard.release(record_cooldown=False)
            break
        except Exception:
            time.sleep(0.05)
    else:
        raise AssertionError("Review guard was not released after client disconnect.")
