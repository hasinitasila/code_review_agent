"""Lightweight string/comment-aware brace and function scanner for JS/TS."""

from __future__ import annotations

import re
from typing import Any

_FUNC_DECL_RE = re.compile(
    r"(?:^|\s)(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$]\w*)?"
)
_CLASS_DECL_RE = re.compile(r"(?:^|\s)(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$]\w*)?")
_ARROW_DECL_RE = re.compile(
    r"(?:const|let|var)\s+([A-Za-z_$]\w*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$]\w*)\s*(?::[^=]+)?=>"
)


def _extract_declaration_name(line_text: str) -> tuple[str, str] | None:
    stripped = line_text.strip()
    if not stripped or stripped.startswith("//"):
        return None
    if m := _CLASS_DECL_RE.search(stripped):
        return ("class", m.group(1) or "anonymous")
    if m := _FUNC_DECL_RE.search(stripped):
        return ("function", m.group(1) or "anonymous")
    if m := _ARROW_DECL_RE.search(stripped):
        return ("function", m.group(1))
    return None


def scan_js_ts_structure(code: str) -> dict[str, Any]:
    """Scan JS/TS code for function/class spans and brace depth, ignoring strings/comments."""
    lines = code.splitlines()
    n = len(code)
    i = 0
    line_no = 1
    depth = 0
    max_depth = 0

    in_single = False
    in_double = False
    in_template = False
    in_line_comment = False
    in_block_comment = False

    # Stack of (open_depth, kind, name, start_line)
    active_blocks: list[tuple[int, str, str, int]] = []
    functions: list[dict[str, Any]] = []
    top_segments: list[tuple[int, int, str]] = []

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if ch == "\n":
            in_line_comment = False
            line_no += 1
            i += 1
            continue

        if in_line_comment:
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if in_single or in_double or in_template:
            if ch == "\\":
                i += 2
                continue
            if in_single and ch == "'":
                in_single = False
            elif in_double and ch == '"':
                in_double = False
            elif in_template and ch == "`":
                in_template = False
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if ch == "`":
            in_template = True
            i += 1
            continue

        if ch == "{":
            decl = _extract_declaration_name(lines[line_no - 1] if line_no <= len(lines) else "")
            if decl is not None:
                kind, name = decl
                active_blocks.append((depth, kind, name, line_no))
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif ch == "}":
            depth = max(0, depth - 1)
            if active_blocks and active_blocks[-1][0] == depth:
                open_depth, kind, name, start_line = active_blocks.pop()
                span = {
                    "name": name,
                    "line_count": (line_no - start_line) + 1,
                    "start_line": start_line,
                    "end_line": line_no,
                }
                if kind == "function":
                    functions.append(span)
                if open_depth == 0:
                    top_segments.append((start_line, line_no, f"{kind}:{name}"))

        i += 1

    syntax_valid = (depth == 0) and not in_block_comment and not in_single and not in_double
    return {
        "functions": functions,
        "top_segments": sorted(top_segments, key=lambda seg: seg[0]),
        "max_nesting_depth": max_depth,
        "syntax_valid": syntax_valid,
    }
