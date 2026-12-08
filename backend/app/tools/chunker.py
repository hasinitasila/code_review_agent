import ast
from typing import Any

from app.tools.js_ts_parser import scan_js_ts_structure
from app.tools.language import normalize_language
from app.tools.static_analysis import is_python_target


def _slice_lines(lines: list[str], start_line: int, end_line: int) -> str:
    return "\n".join(lines[start_line - 1 : end_line])


def _split_line_blocks(
    lines: list[str],
    base_start_line: int,
    max_chars: int,
    label_prefix: str,
    overlap_lines: int = 3,
) -> list[dict[str, Any]]:
    if not lines:
        return [
            {
                "start_line": base_start_line,
                "end_line": base_start_line,
                "text": "",
                "label": label_prefix,
            }
        ]

    chunks: list[dict[str, Any]] = []
    idx = 0
    total = len(lines)
    block_num = 1

    while idx < total:
        end_idx = idx
        char_count = 0

        while end_idx < total:
            line_len = len(lines[end_idx]) + 1
            if end_idx > idx and char_count + line_len > max_chars:
                break
            char_count += line_len
            end_idx += 1

        block_text = "\n".join(lines[idx:end_idx])
        chunks.append(
            {
                "start_line": base_start_line + idx,
                "end_line": base_start_line + end_idx - 1,
                "text": block_text,
                "label": f"{label_prefix}_part_{block_num}" if (idx > 0 or end_idx < total) else label_prefix,
            }
        )
        block_num += 1

        if end_idx >= total:
            break

        step_back = min(overlap_lines, max(0, (end_idx - idx) - 1))
        idx = end_idx - step_back

    return chunks


def _node_span(node: ast.AST) -> tuple[int, int]:
    decorators = getattr(node, "decorator_list", []) or []
    start_line = min([node.lineno] + [d.lineno for d in decorators])
    end_line = getattr(node, "end_lineno", None) or node.lineno
    return start_line, end_line


def chunk_code(
    code: str,
    language: str | None = "python",
    max_chars: int = 6000,
) -> list[dict[str, Any]]:
    """Split code into reviewable chunks while preserving 1-based line offsets."""
    lines = code.splitlines()
    total_lines = max(1, len(lines))

    if len(code) <= max_chars:
        return [
            {
                "start_line": 1,
                "end_line": total_lines,
                "text": code,
                "label": "module",
            }
        ]

    if is_python_target(filename=None, language=language):
        try:
            tree = ast.parse(code)
            return _chunk_python_ast(lines, tree, max_chars=max_chars)
        except SyntaxError:
            pass

    norm_lang = normalize_language(language)
    if norm_lang in {"javascript", "typescript"}:
        return _chunk_js_ts(lines, code, max_chars=max_chars)

    return _split_line_blocks(
        lines,
        base_start_line=1,
        max_chars=max_chars,
        label_prefix="block",
        overlap_lines=3,
    )


def _chunk_js_ts(
    lines: list[str],
    code: str,
    max_chars: int,
) -> list[dict[str, Any]]:
    scanned = scan_js_ts_structure(code)
    raw_segments: list[tuple[int, int, str]] = scanned["top_segments"]
    if not raw_segments:
        return _split_line_blocks(
            lines,
            base_start_line=1,
            max_chars=max_chars,
            label_prefix="block",
            overlap_lines=3,
        )

    segments: list[tuple[int, int, str]] = []
    cursor = 1
    total_lines = len(lines)
    for start_line, end_line, label in raw_segments:
        if start_line > cursor:
            gap_text = _slice_lines(lines, cursor, start_line - 1)
            if gap_text.strip():
                segments.append((cursor, start_line - 1, "module_code"))
        segments.append((start_line, end_line, label))
        cursor = end_line + 1

    if cursor <= total_lines:
        tail_text = _slice_lines(lines, cursor, total_lines)
        if tail_text.strip():
            segments.append((cursor, total_lines, "module_code"))

    chunks: list[dict[str, Any]] = []
    for start_line, end_line, label in segments:
        text = _slice_lines(lines, start_line, end_line)
        if len(text) <= max_chars:
            chunks.append(
                {
                    "start_line": start_line,
                    "end_line": end_line,
                    "text": text,
                    "label": label,
                }
            )
        else:
            seg_lines = lines[start_line - 1 : end_line]
            chunks.extend(
                _split_line_blocks(
                    seg_lines,
                    base_start_line=start_line,
                    max_chars=max_chars,
                    label_prefix=label,
                    overlap_lines=3,
                )
            )
    return chunks


def _chunk_python_ast(
    lines: list[str],
    tree: ast.Module,
    max_chars: int,
) -> list[dict[str, Any]]:
    segments: list[tuple[int, int, str]] = []
    cursor = 1
    total_lines = len(lines)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start_line, end_line = _node_span(node)
            if start_line > cursor:
                gap_text = _slice_lines(lines, cursor, start_line - 1)
                if gap_text.strip():
                    segments.append((cursor, start_line - 1, "module_code"))
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            segments.append((start_line, end_line, f"{kind}:{node.name}"))
            cursor = end_line + 1

    if cursor <= total_lines:
        tail_text = _slice_lines(lines, cursor, total_lines)
        if tail_text.strip() or not segments:
            segments.append((cursor, total_lines, "module_code"))

    if not segments:
        return _split_line_blocks(
            lines,
            base_start_line=1,
            max_chars=max_chars,
            label_prefix="module",
            overlap_lines=3,
        )

    chunks: list[dict[str, Any]] = []
    for start_line, end_line, label in segments:
        text = _slice_lines(lines, start_line, end_line)
        if len(text) <= max_chars:
            chunks.append(
                {
                    "start_line": start_line,
                    "end_line": end_line,
                    "text": text,
                    "label": label,
                }
            )
        else:
            seg_lines = lines[start_line - 1 : end_line]
            chunks.extend(
                _split_line_blocks(
                    seg_lines,
                    base_start_line=start_line,
                    max_chars=max_chars,
                    label_prefix=label,
                    overlap_lines=3,
                )
            )

    return chunks
