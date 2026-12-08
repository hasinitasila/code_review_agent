"""SSRF-hardened public GitHub file and PR diff fetcher."""

from __future__ import annotations

import ipaddress
from pathlib import Path, PurePosixPath
import re
import socket
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from app.config import Settings
from app.files.zip_extract import ALLOWED_EXTENSIONS, IGNORED_DIRS, sanitize_display_path
from app.tools.diff_parser import parse_unified_diff
from app.tools.language import detect_language

ALLOWED_GITHUB_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "raw.githubusercontent.com",
    }
)

MAX_REDIRECT_HOPS = 3
USER_AGENT = "CodeReviewAgent/0.1"

_OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_PR_NUM_RE = re.compile(r"^\d{1,10}$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")


class GitHubFetchError(Exception):
    """Error raised when GitHub URL validation or fetching fails."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(item[4][0]) for item in infos if item[4]]


def _validate_public_ip(ip_str: str) -> None:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise GitHubFetchError("Resolved address is not a valid IP.", status_code=400) from exc

    if (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    ):
        raise GitHubFetchError(
            f"Blocked non-public IP address ({ip_str}).",
            status_code=400,
        )


def _validate_url_security(
    url: str,
    resolver: Callable[[str, int], list[str]],
) -> tuple[str, str]:
    if not url or not url.strip():
        raise GitHubFetchError("GitHub URL cannot be empty.", status_code=400)

    cleaned = url.strip()
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        raise GitHubFetchError("Invalid control characters in URL.", status_code=400)

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise GitHubFetchError("Only HTTPS GitHub URLs are allowed.", status_code=400)

    if parsed.username is not None or parsed.password is not None:
        raise GitHubFetchError("URLs with userinfo are not allowed.", status_code=400)

    if parsed.port not in (None, 443):
        raise GitHubFetchError("Only port 443 is allowed.", status_code=400)

    hostname = (parsed.hostname or "").lower()
    if not hostname or not hostname.isascii() or "xn--" in hostname:
        raise GitHubFetchError("Blocked or non-ASCII hostname.", status_code=400)

    try:
        ipaddress.ip_address(hostname)
        raise GitHubFetchError("IP literal hosts are not allowed.", status_code=400)
    except ValueError:
        pass

    if hostname not in ALLOWED_GITHUB_HOSTS:
        raise GitHubFetchError(
            f"Host '{hostname}' is not in the GitHub allow-list.",
            status_code=400,
        )

    try:
        resolved_ips = resolver(hostname, 443)
    except OSError as exc:
        raise GitHubFetchError("Could not resolve GitHub host.", status_code=502) from exc

    if not resolved_ips:
        raise GitHubFetchError("Host resolution returned no addresses.", status_code=502)

    for ip in resolved_ips:
        _validate_public_ip(ip)

    return hostname, parsed.path


def _rewrite_github_url(raw_url: str) -> tuple[str, dict[str, str], bool, str]:
    """Validate URL shape and convert to API/raw fetch URL.

    Returns (target_url, headers, is_pr_diff, display_filename).
    """
    parsed = urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    headers = {"User-Agent": USER_AGENT}

    if host == "github.com":
        # /owner/repo/pull/123
        if len(parts) == 4 and parts[2] == "pull":
            owner, repo, _, pr_num = parts
            if not _OWNER_REPO_RE.match(owner) or not _OWNER_REPO_RE.match(repo) or not _PR_NUM_RE.match(pr_num):
                raise GitHubFetchError("Invalid GitHub pull request URL.", status_code=400)
            api_url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}"
            headers["Accept"] = "application/vnd.github.diff"
            return api_url, headers, True, f"pr-{pr_num}.diff"

        # /owner/repo/blob/ref/path...
        if len(parts) >= 5 and parts[2] == "blob":
            owner, repo, _, ref = parts[:4]
            file_path = "/".join(parts[4:])
            if (
                not _OWNER_REPO_RE.match(owner)
                or not _OWNER_REPO_RE.match(repo)
                or not _REF_RE.match(ref)
                or ".." in PurePosixPath(file_path).parts
            ):
                raise GitHubFetchError("Invalid GitHub blob URL.", status_code=400)
            raw_target = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{file_path}"
            return raw_target, headers, False, file_path

        raise GitHubFetchError(
            "Unsupported GitHub URL. Provide a public /pull/<n> or /blob/<ref>/<path> URL.",
            status_code=400,
        )

    if host == "raw.githubusercontent.com":
        if len(parts) < 4:
            raise GitHubFetchError("Invalid raw.githubusercontent.com URL.", status_code=400)
        owner, repo, ref = parts[:3]
        file_path = "/".join(parts[3:])
        if (
            not _OWNER_REPO_RE.match(owner)
            or not _OWNER_REPO_RE.match(repo)
            or not _REF_RE.match(ref)
            or ".." in PurePosixPath(file_path).parts
        ):
            raise GitHubFetchError("Invalid raw.githubusercontent.com path.", status_code=400)
        return raw_url.strip(), headers, False, file_path

    raise GitHubFetchError("Unsupported GitHub URL host.", status_code=400)


def _split_pr_diff_by_file(
    diff_text: str,
    *,
    max_files_per_batch: int,
    max_code_chars: int,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    parsed = parse_unified_diff(diff_text)
    files_out: list[dict[str, Any]] = []
    skipped_out: list[dict[str, str]] = []

    for entry in parsed.get("files", []):
        raw_path = entry.get("new_path") or entry.get("old_path") or "unknown"
        if raw_path == "/dev/null":
            raw_path = entry.get("old_path") or "unknown"
        norm_path = sanitize_display_path(raw_path)
        parts = PurePosixPath(norm_path).parts
        if ".." in parts:
            skipped_out.append({"path": norm_path, "reason": "Unsafe path traversal"})
            continue
        if any(part in IGNORED_DIRS for part in parts[:-1]):
            skipped_out.append({"path": norm_path, "reason": "Ignored directory"})
            continue

        ext = Path(norm_path).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            skipped_out.append({"path": norm_path, "reason": f"Unsupported extension '{ext or 'none'}'"})
            continue
        if norm_path.lower().endswith(".min.js"):
            skipped_out.append({"path": norm_path, "reason": "Minified asset"})
            continue

        hunk_lines: list[str] = [f"--- a/{norm_path}", f"+++ b/{norm_path}"]
        for hunk in entry.get("hunks", []):
            hunk_lines.append(hunk.get("header", "@@ -1,1 +1,1 @@"))
            for ln in hunk.get("lines", []):
                prefix = "+" if ln["type"] == "add" else ("-" if ln["type"] == "del" else " ")
                hunk_lines.append(f"{prefix}{ln['content']}")
        file_diff = "\n".join(hunk_lines) + "\n"

        if len(file_diff) > max_code_chars:
            skipped_out.append({"path": norm_path, "reason": f"Exceeds {max_code_chars} character limit"})
            continue
        if len(files_out) >= max_files_per_batch:
            skipped_out.append({"path": norm_path, "reason": f"Batch file limit ({max_files_per_batch}) reached"})
            continue

        files_out.append(
            {
                "path": norm_path,
                "language": detect_language(filename=norm_path, code=file_diff),
                "mode": "diff",
                "size": len(file_diff),
                "content": file_diff,
            }
        )

    return files_out, skipped_out


def fetch_github(
    url: str,
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
    resolver: Callable[[str, int], list[str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Fetch a public GitHub file or PR diff with strict SSRF and size protections."""
    if not settings.github_fetch_enabled:
        raise GitHubFetchError("GitHub fetch is disabled by server configuration.", status_code=403)

    resolve_fn = resolver or _default_resolver
    _validate_url_security(url, resolve_fn)
    current_url, headers, is_pr_diff, display_path = _rewrite_github_url(url)

    client_kwargs: dict[str, Any] = {
        "follow_redirects": False,
        "timeout": float(settings.github_fetch_timeout_seconds),
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        with httpx.Client(**client_kwargs) as client:
            hops = 0
            while True:
                _validate_url_security(current_url, resolve_fn)
                with client.stream("GET", current_url, headers=headers) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        hops += 1
                        if hops > MAX_REDIRECT_HOPS:
                            raise GitHubFetchError("Too many redirects from GitHub.", status_code=400)
                        location = resp.headers.get("location", "").strip()
                        if not location:
                            raise GitHubFetchError("Redirect missing Location header.", status_code=502)
                        current_url = location
                        continue

                    if resp.status_code == 404:
                        raise GitHubFetchError(
                            "GitHub resource not found or repository is private.",
                            status_code=404,
                        )
                    if resp.status_code in (403, 429):
                        raise GitHubFetchError(
                            "GitHub access forbidden or rate limit exceeded.",
                            status_code=resp.status_code,
                        )
                    if resp.status_code >= 400:
                        raise GitHubFetchError(
                            f"GitHub returned HTTP {resp.status_code}.",
                            status_code=502,
                        )

                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > settings.github_max_bytes:
                            raise GitHubFetchError(
                                f"GitHub response exceeds {settings.github_max_bytes} byte limit.",
                                status_code=413,
                            )
                        chunks.append(chunk)
                    raw_bytes = b"".join(chunks)
                    break
    except httpx.TimeoutException as exc:
        raise GitHubFetchError("Timed out while fetching from GitHub.", status_code=504) from exc
    except httpx.HTTPError as exc:
        raise GitHubFetchError("Network error while fetching from GitHub.", status_code=502) from exc

    if b"\x00" in raw_bytes:
        raise GitHubFetchError("Fetched GitHub content appears to be binary (contains NUL bytes).", status_code=400)

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GitHubFetchError("Fetched GitHub content is not valid UTF-8.", status_code=400) from exc

    if not text.strip():
        return [], [{"path": display_path, "reason": "Empty content"}]

    if is_pr_diff:
        return _split_pr_diff_by_file(
            text,
            max_files_per_batch=settings.max_files_per_batch,
            max_code_chars=settings.max_code_chars,
        )

    norm_path = sanitize_display_path(display_path)
    ext = Path(norm_path).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise GitHubFetchError(f"Unsupported file extension '{ext or 'none'}'.", status_code=400)
    if len(text) > settings.max_code_chars:
        raise GitHubFetchError(
            f"Fetched file exceeds {settings.max_code_chars} character limit.",
            status_code=413,
        )

    mode = "diff" if ext in {".patch", ".diff"} else "code"
    language = detect_language(filename=norm_path, code=text)
    return (
        [
            {
                "path": norm_path,
                "language": language,
                "mode": mode,
                "size": len(text),
                "content": text,
            }
        ],
        [],
    )
