import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.files.github_fetch import GitHubFetchError, fetch_github
from app.main import app


def _public_resolver(host: str, port: int) -> list[str]:
    return ["140.82.112.4"]


def _private_resolver(host: str, port: int) -> list[str]:
    return ["127.0.0.1"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/org/repo/pull/1",
        "https://user:pass@github.com/org/repo/pull/1",
        "https://github.com.evil.com/org/repo/pull/1",
        "https://evilgithub.com/org/repo/pull/1",
        "https://140.82.112.4/org/repo/pull/1",
        "https://github.com:8443/org/repo/pull/1",
        "https://g\u0456thub.com/org/repo/pull/1",
        "https://github.com/org$bad/repo/pull/1",
        "https://github.com/org/repo/blob/main/../../etc/passwd",
    ],
)
def test_github_url_validation_rejects_unsafe_urls(bad_url: str) -> None:
    cfg = Settings(github_fetch_enabled=True)
    with pytest.raises(GitHubFetchError):
        fetch_github(bad_url, cfg, resolver=_public_resolver)


def test_github_fetch_pr_diff_redirects_limits_and_errors() -> None:
    cfg = Settings(github_fetch_enabled=True, max_files_per_batch=5, github_max_bytes=5000)

    pr_diff = (
        "diff --git a/src/app.py b/src/app.py\n"
        "--- a/src/app.py\n"
        "+++ b/src/app.py\n"
        "@@ -1,2 +1,3 @@\n"
        " x = 1\n"
        "+y = eval(input())\n"
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -1 +1 @@\n"
        "-a\n+b\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(200, text=pr_diff)
        return httpx.Response(404)

    files, skipped = fetch_github(
        "https://github.com/octocat/hello/pull/42",
        cfg,
        transport=httpx.MockTransport(handler),
        resolver=_public_resolver,
    )
    assert len(files) == 1
    assert files[0]["path"] == "src/app.py"
    assert files[0]["mode"] == "diff"
    assert files[0]["language"] == "python"
    assert len(skipped) == 1

    # Redirect to disallowed host blocked
    def bad_redir(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://evil.example.com/payload"})

    with pytest.raises(GitHubFetchError):
        fetch_github(
            "https://github.com/octocat/hello/blob/main/app.py",
            cfg,
            transport=httpx.MockTransport(bad_redir),
            resolver=_public_resolver,
        )

    # Redirect to private IP blocked
    def priv_redir(request: httpx.Request) -> httpx.Response:
        if "first" in str(request.url):
            return httpx.Response(
                302,
                headers={"Location": "https://raw.githubusercontent.com/octocat/hello/main/app.py"},
            )
        return httpx.Response(200, text="x = 1")

    with pytest.raises(GitHubFetchError):
        fetch_github(
            "https://github.com/octocat/hello/blob/main/first.py",
            cfg,
            transport=httpx.MockTransport(priv_redir),
            resolver=_private_resolver,
        )

    # Too many redirects
    def loop_redir(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"Location": "https://raw.githubusercontent.com/octocat/hello/main/a.py"},
        )

    with pytest.raises(GitHubFetchError, match="Too many redirects"):
        fetch_github(
            "https://raw.githubusercontent.com/octocat/hello/main/a.py",
            cfg,
            transport=httpx.MockTransport(loop_redir),
            resolver=_public_resolver,
        )

    # Over byte cap (github_max_bytes >= 1024 per Settings validation)
    small_cfg = Settings(github_fetch_enabled=True, github_max_bytes=1024)
    oversized_body = "x = 1\n" * 400
    assert len(oversized_body.encode("utf-8")) > 1024
    with pytest.raises(GitHubFetchError, match="byte limit"):
        fetch_github(
            "https://raw.githubusercontent.com/octocat/hello/main/a.py",
            small_cfg,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, text=oversized_body)),
            resolver=_public_resolver,
        )

    # NUL bytes
    with pytest.raises(GitHubFetchError, match="NUL"):
        fetch_github(
            "https://raw.githubusercontent.com/octocat/hello/main/a.py",
            cfg,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"a\x00b")),
            resolver=_public_resolver,
        )

    # 403/404/429 mapping
    for status in (403, 404, 429):
        with pytest.raises(GitHubFetchError) as exc_info:
            fetch_github(
                "https://raw.githubusercontent.com/octocat/hello/main/a.py",
                cfg,
                transport=httpx.MockTransport(lambda req, s=status: httpx.Response(s, text="secret")),
                resolver=_public_resolver,
            )
        assert exc_info.value.status_code == status
        assert "secret" not in exc_info.value.message

    # Disabled flag -> 403
    disabled_cfg = Settings(github_fetch_enabled=False)
    with pytest.raises(GitHubFetchError) as dis_exc:
        fetch_github("https://github.com/octocat/hello/pull/1", disabled_cfg)
    assert dis_exc.value.status_code == 403

    client = TestClient(app)
    assert client.post("/files/fetch-github", json={"url": "http://bad"}).status_code == 400
