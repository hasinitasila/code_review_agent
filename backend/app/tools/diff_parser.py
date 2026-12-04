import re
from typing import Any

HUNK_HEADER_RE = re.compile(
    r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@(.*)$"
)


def _clean_diff_path(raw_path: str) -> str:
    path = raw_path.strip()
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def parse_unified_diff(diff_text: str) -> dict[str, Any]:
    """Parse a unified diff into files, hunks, and new-file line numbers."""
    files: list[dict[str, Any]] = []
    current_file: dict[str, Any] | None = None
    current_hunk: dict[str, Any] | None = None
    old_line = 0
    new_line = 0

    def ensure_file() -> dict[str, Any]:
        nonlocal current_file
        if current_file is None:
            current_file = {
                "old_path": "unknown",
                "new_path": "unknown",
                "hunks": [],
            }
            files.append(current_file)
        return current_file

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("diff --git "):
            parts = raw_line.split()
            old_path = _clean_diff_path(parts[2]) if len(parts) >= 4 else "unknown"
            new_path = _clean_diff_path(parts[3]) if len(parts) >= 4 else "unknown"
            current_file = {
                "old_path": old_path,
                "new_path": new_path,
                "hunks": [],
            }
            files.append(current_file)
            current_hunk = None
            continue

        if raw_line.startswith("--- "):
            path = _clean_diff_path(raw_line[4:])
            if current_file is None or current_file["hunks"]:
                current_file = {
                    "old_path": path,
                    "new_path": path,
                    "hunks": [],
                }
                files.append(current_file)
            else:
                current_file["old_path"] = path
            current_hunk = None
            continue

        if raw_line.startswith("+++ "):
            target = ensure_file()
            target["new_path"] = _clean_diff_path(raw_line[4:])
            continue

        hunk_match = HUNK_HEADER_RE.match(raw_line)
        if hunk_match:
            target = ensure_file()
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2) or "1")
            new_start = int(hunk_match.group(3))
            new_count = int(hunk_match.group(4) or "1")
            old_line = old_start
            new_line = new_start
            current_hunk = {
                "old_start": old_start,
                "old_count": old_count,
                "new_start": new_start,
                "new_count": new_count,
                "header": raw_line,
                "lines": [],
                "added_lines": [],
            }
            target["hunks"].append(current_hunk)
            continue

        if current_hunk is None:
            continue

        if raw_line.startswith("+"):
            content = raw_line[1:]
            current_hunk["lines"].append(
                {
                    "type": "add",
                    "old_line": None,
                    "new_line": new_line,
                    "content": content,
                }
            )
            current_hunk["added_lines"].append(
                {"line_number": new_line, "content": content}
            )
            new_line += 1
        elif raw_line.startswith("-"):
            current_hunk["lines"].append(
                {
                    "type": "del",
                    "old_line": old_line,
                    "new_line": None,
                    "content": raw_line[1:],
                }
            )
            old_line += 1
        elif raw_line.startswith(" ") or raw_line == "":
            content = raw_line[1:] if raw_line.startswith(" ") else ""
            current_hunk["lines"].append(
                {
                    "type": "context",
                    "old_line": old_line,
                    "new_line": new_line,
                    "content": content,
                }
            )
            old_line += 1
            new_line += 1

    return {"mode": "diff", "files": files}


def rebuild_changed_code_with_context(
    parsed_diff: dict[str, Any],
    context_lines: int = 3,
) -> list[dict[str, Any]]:
    """Rebuild new-file changed code with surrounding context lines for each file."""
    rebuilt_files: list[dict[str, Any]] = []

    for file_entry in parsed_diff.get("files", []):
        filename = file_entry.get("new_path") or file_entry.get("old_path") or "unknown"
        hunk_snippets: list[dict[str, Any]] = []
        added_numbers: list[int] = []
        combined_code_lines: list[str] = []

        for hunk in file_entry.get("hunks", []):
            new_side_lines = [
                line for line in hunk.get("lines", []) if line["type"] in ("add", "context")
            ]
            if not new_side_lines:
                continue

            changed_indices = [
                idx for idx, line in enumerate(new_side_lines) if line["type"] == "add"
            ]
            if changed_indices:
                min_idx = max(0, min(changed_indices) - context_lines)
                max_idx = min(len(new_side_lines) - 1, max(changed_indices) + context_lines)
                window = new_side_lines[min_idx : max_idx + 1]
            else:
                window = new_side_lines

            annotated_lines: list[str] = []
            plain_lines: list[str] = []
            for entry in window:
                marker = "+" if entry["type"] == "add" else " "
                line_no = entry["new_line"]
                annotated_lines.append(f"{line_no:>4} {marker} {entry['content']}")
                plain_lines.append(entry["content"])
                if entry["type"] == "add" and line_no is not None:
                    added_numbers.append(line_no)

            combined_code_lines.extend(plain_lines)
            hunk_snippets.append(
                {
                    "start_line": window[0]["new_line"],
                    "end_line": window[-1]["new_line"],
                    "added_lines": [
                        entry["new_line"]
                        for entry in window
                        if entry["type"] == "add" and entry["new_line"] is not None
                    ],
                    "annotated_code": "\n".join(annotated_lines),
                    "code": "\n".join(plain_lines),
                }
            )

        rebuilt_files.append(
            {
                "filename": filename,
                "added_line_numbers": added_numbers,
                "hunks": hunk_snippets,
                "code": "\n".join(combined_code_lines),
            }
        )

    return rebuilt_files


def parse_code_or_diff(
    text: str,
    mode: str = "code",
    filename: str | None = None,
) -> dict[str, Any]:
    """Handle either unified diff input or plain code input uniformly."""
    if mode == "diff":
        parsed = parse_unified_diff(text)
        parsed["rebuilt_files"] = rebuild_changed_code_with_context(parsed)
        return parsed

    lines = text.splitlines()
    file_name = filename or "snippet.py"
    numbered_lines = [
        {"type": "add", "old_line": None, "new_line": idx, "content": line}
        for idx, line in enumerate(lines, start=1)
    ]
    parsed = {
        "mode": "code",
        "files": [
            {
                "old_path": file_name,
                "new_path": file_name,
                "hunks": [
                    {
                        "old_start": 1,
                        "old_count": 0,
                        "new_start": 1,
                        "new_count": len(lines),
                        "header": f"@@ -1,0 +1,{len(lines)} @@",
                        "lines": numbered_lines,
                        "added_lines": [
                            {"line_number": idx, "content": line}
                            for idx, line in enumerate(lines, start=1)
                        ],
                    }
                ],
            }
        ],
    }
    parsed["rebuilt_files"] = [
        {
            "filename": file_name,
            "added_line_numbers": list(range(1, len(lines) + 1)),
            "hunks": [
                {
                    "start_line": 1,
                    "end_line": max(1, len(lines)),
                    "added_lines": list(range(1, len(lines) + 1)),
                    "annotated_code": "\n".join(
                        f"{idx:>4}   {line}" for idx, line in enumerate(lines, start=1)
                    ),
                    "code": text,
                }
            ],
            "code": text,
        }
    ]
    return parsed
