"""Language detection for code and diff inputs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

SupportedLanguage = Literal["python", "javascript", "typescript", "other"]

_EXT_MAP: dict[str, SupportedLanguage] = {
    ".py": "python",
    ".pyi": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
}

_TS_HINT_RE = re.compile(
    r"(^\s*(?:export\s+)?(?:interface|type)\s+[A-Za-z_]\w*\b"
    r"|:\s*(?:string|number|boolean|unknown|any|never|void)\b"
    r"|\bas\s+(?:const|any|unknown)\b"
    r"|!\.)",
    re.MULTILINE,
)

_JS_HINT_RE = re.compile(
    r"(^\s*(?:const|let|var)\s+[A-Za-z_$]\w*\s*="
    r"|^\s*(?:export\s+(?:default\s+)?(?:async\s+)?function|function)\s+[A-Za-z_$]\w*\s*\("
    r"|=>"
    r"|\brequire\s*\("
    r"|\bmodule\.exports\b"
    r"|^\s*import\s+.*?\s+from\s+['\"])",
    re.MULTILINE,
)

_PY_HINT_RE = re.compile(
    r"(^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->\s*[^:]+)?:"
    r"|^\s*class\s+[A-Za-z_]\w*(?:\([^)]*\))?\s*:"
    r"|^\s*(?:from\s+\S+\s+import|import\s+[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*$"
    r"|^\s*(?:elif\b.*:|except\b.*:))",
    re.MULTILINE,
)


def normalize_language(language: str | None) -> str:
    """Normalize common language aliases into canonical names or 'auto'."""
    if not language or not language.strip():
        return ""
    cleaned = language.strip().lower()
    aliases = {
        "py": "python",
        "python": "python",
        "js": "javascript",
        "javascript": "javascript",
        "ts": "typescript",
        "typescript": "typescript",
        "auto": "auto",
        "other": "other",
    }
    return aliases.get(cleaned, "other")


def detect_language(
    filename: str | None = None,
    code: str = "",
) -> SupportedLanguage:
    """Detect language from filename extension first, then content heuristics."""
    if filename:
        ext = Path(filename.strip()).suffix.lower()
        if ext in _EXT_MAP:
            return _EXT_MAP[ext]

    text = code or ""
    first_line = text.splitlines()[0].lower() if text.splitlines() else ""
    if first_line.startswith("#!"):
        if "python" in first_line:
            return "python"
        if any(tok in first_line for tok in ("node", "deno", "bun")):
            return "javascript"

    if _PY_HINT_RE.search(text):
        return "python"
    if _TS_HINT_RE.search(text):
        return "typescript"
    if _JS_HINT_RE.search(text):
        return "javascript"
    return "other"


def resolve_language(
    filename: str | None = None,
    code: str = "",
    explicit_language: str | None = None,
) -> SupportedLanguage:
    """Resolve target language: explicit language wins unless 'auto' or empty."""
    norm = normalize_language(explicit_language)
    if norm and norm != "auto":
        return norm  # type: ignore[return-value]
    return detect_language(filename=filename, code=code)
