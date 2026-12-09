"""In-memory safe Zip archive extraction for batch code review."""

from __future__ import annotations

import io
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile
import zlib
from typing import Any

from app.tools.language import detect_language

ALLOWED_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".patch",
    ".diff",
}

IGNORED_DIRS = {
    "node_modules",
    ".git",
    "vendor",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
}

NESTED_ARCHIVE_EXTS = {
    ".zip",
    ".tar",
    ".gz",
    ".tgz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
}

_DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_PATH_LENGTH = 240


class ZipValidationError(ValueError):
    """Raised when an uploaded Zip archive violates whole-archive safety limits."""


def sanitize_display_path(raw_path: str) -> str:
    """Normalize and strip control characters from a path for safe display/events."""
    cleaned = _CONTROL_CHAR_RE.sub("", str(raw_path or ""))
    cleaned = cleaned.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned[:MAX_PATH_LENGTH]


def _check_unsafe_path(raw_name: str) -> str | None:
    if not raw_name or _CONTROL_CHAR_RE.search(raw_name):
        return "Path contains NUL or control characters"
    if "\\" in raw_name:
        return "Backslash path separators are not allowed"
    if raw_name.startswith("/"):
        return "Absolute paths are not allowed"
    if _DRIVE_LETTER_RE.match(raw_name):
        return "Drive-letter paths are not allowed"

    posix = PurePosixPath(raw_name)
    if ".." in posix.parts:
        return "Path traversal ('..') is not allowed"
    return None


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    unix_mode = (info.external_attr >> 16) & 0o170000
    return stat.S_ISLNK(unix_mode)


def extract_zip(
    data: bytes,
    *,
    max_zip_bytes: int = 2_000_000,
    max_zip_entries: int = 500,
    max_uncompressed_total_bytes: int = 5_000_000,
    max_compression_ratio: int = 100,
    max_files_per_batch: int = 10,
    max_code_chars: int = 20_000,
) -> tuple[list[dict[str, Any]], list[dict[str, str]], dict[str, int]]:
    """Safely extract reviewable source/diff files from Zip bytes strictly in memory."""
    if not data:
        raise ZipValidationError("Uploaded Zip file is empty.")
    if len(data) > max_zip_bytes:
        raise ZipValidationError(
            f"Zip archive exceeds maximum compressed size ({len(data)} > {max_zip_bytes} bytes)."
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(data), mode="r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ZipValidationError("Invalid or corrupt Zip archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_zip_entries:
            raise ZipValidationError(
                f"Zip archive has too many entries ({len(infos)} > {max_zip_entries})."
            )

        declared_total = sum(max(0, info.file_size) for info in infos)
        if declared_total > max_uncompressed_total_bytes:
            raise ZipValidationError(
                f"Declared uncompressed size exceeds limit ({declared_total} > {max_uncompressed_total_bytes} bytes)."
            )

        for info in infos:
            if info.flag_bits & 0x1:
                raise ZipValidationError(
                    "Encrypted Zip archives are not supported."
                )

        files: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        total_bytes_read = 0
        # Cap individual entry read so even UTF-8 multi-byte chars cannot exceed limit
        per_entry_byte_cap = min(max_code_chars * 4, max_uncompressed_total_bytes)

        for info in infos:
            raw_name = info.filename
            safe_path = sanitize_display_path(raw_name) or "<unnamed>"

            if info.is_dir() or raw_name.endswith(("/", "\\")):
                skipped.append({"path": safe_path, "reason": "Directory"})
                continue

            unsafe_reason = _check_unsafe_path(raw_name)
            if unsafe_reason:
                skipped.append({"path": safe_path, "reason": unsafe_reason})
                continue

            if _is_symlink(info):
                skipped.append({"path": safe_path, "reason": "Symlink entries are skipped"})
                continue

            norm_path = sanitize_display_path(raw_name)
            parts = PurePosixPath(norm_path).parts
            if any(part in IGNORED_DIRS for part in parts[:-1]):
                skipped.append({"path": norm_path, "reason": "Ignored directory"})
                continue

            ext = Path(norm_path).suffix.lower()
            if ext in NESTED_ARCHIVE_EXTS:
                skipped.append({"path": norm_path, "reason": "Nested archive"})
                continue

            if norm_path.lower().endswith(".min.js") or norm_path.lower().endswith(".min.css"):
                skipped.append({"path": norm_path, "reason": "Minified asset"})
                continue

            if ext not in ALLOWED_EXTENSIONS:
                skipped.append({"path": norm_path, "reason": f"Unsupported extension '{ext or 'none'}'"})
                continue

            if len(files) >= max_files_per_batch:
                skipped.append({"path": norm_path, "reason": f"Batch file limit ({max_files_per_batch}) reached"})
                continue

            remaining_total = max_uncompressed_total_bytes - total_bytes_read
            read_limit = min(per_entry_byte_cap, remaining_total)
            if read_limit <= 0:
                skipped.append({"path": norm_path, "reason": "Total uncompressed size limit reached"})
                continue

            try:
                with zf.open(info, mode="r") as member:
                    raw_bytes = member.read(read_limit + 1)
            except RuntimeError as exc:
                raise ZipValidationError("Encrypted or unreadable Zip entry.") from exc
            except (zipfile.BadZipFile, OSError, zlib.error, EOFError):
                skipped.append({"path": norm_path, "reason": "Corrupt Zip entry"})
                continue

            actual_size = len(raw_bytes)
            if actual_size > read_limit:
                skipped.append(
                    {"path": norm_path, "reason": "Entry exceeds uncompressed size or character limit"}
                )
                continue

            comp_size = max(0, info.compress_size)
            if actual_size > 0 and (
                (comp_size == 0 and actual_size > max_compression_ratio)
                or (comp_size > 0 and (actual_size / comp_size) > max_compression_ratio)
            ):
                skipped.append(
                    {"path": norm_path, "reason": "Compression ratio exceeds safety limit"}
                )
                continue

            total_bytes_read += actual_size

            if b"\x00" in raw_bytes:
                skipped.append({"path": norm_path, "reason": "Binary file (NUL bytes)"})
                continue

            try:
                content = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                skipped.append({"path": norm_path, "reason": "Non-UTF-8 text"})
                continue

            if not content.strip():
                skipped.append({"path": norm_path, "reason": "Empty file"})
                continue

            if len(content) > max_code_chars:
                skipped.append(
                    {"path": norm_path, "reason": f"Exceeds {max_code_chars} character limit"}
                )
                continue

            mode = "diff" if ext in {".patch", ".diff"} else "code"
            language = detect_language(filename=norm_path, code=content)
            files.append(
                {
                    "path": norm_path,
                    "language": language,
                    "mode": mode,
                    "size": len(content),
                    "content": content,
                }
            )

        totals = {
            "entries": len(infos),
            "accepted": len(files),
            "skipped": len(skipped),
            "uncompressed_bytes": total_bytes_read,
        }
        return files, skipped, totals
