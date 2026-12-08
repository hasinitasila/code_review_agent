"""CLI entrypoint: python -m codereview review <path> ..."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.reports import to_markdown, to_sarif
from app.schemas import ReviewRequest, Severity

_SEVERITY_RANK: dict[str, int] = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1,
    "info": 0,
}


def _should_fail(findings: list, fail_on: str) -> bool:
    if fail_on == "none":
        return False
    threshold = _SEVERITY_RANK.get(fail_on, 99)
    return any(_SEVERITY_RANK.get(getattr(f, "severity", "info"), 0) >= threshold for f in findings)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codereview",
        description="Run CodeReview Agent static + AI code review from the command line.",
    )
    sub = parser.add_subparsers(dest="command")

    rev = sub.add_parser("review", help="Review a source file or unified diff.")
    rev.add_argument("path", help="Path to the file or diff to review.")
    rev.add_argument(
        "--format",
        choices=("json", "md", "sarif"),
        default="json",
        help="Output format (default: json).",
    )
    rev.add_argument(
        "--language",
        default="auto",
        help="Target language or 'auto' (default: auto).",
    )
    rev.add_argument(
        "--mode",
        choices=("code", "diff"),
        default=None,
        help="Review mode; defaults to diff for .patch/.diff files, otherwise code.",
    )
    rev.add_argument(
        "--output",
        default=None,
        help="Write report to file instead of stdout.",
    )
    rev.add_argument(
        "--fail-on",
        choices=("critical", "high", "medium", "low", "none"),
        default="none",
        help="Exit with code 1 when any finding meets or exceeds this severity (default: none).",
    )
    rev.add_argument(
        "--no-history",
        action="store_true",
        default=True,
        help="Do not save CLI review to SQLite history (default behavior).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code != 0 else 0

    if args.command != "review":
        parser.print_help(sys.stderr)
        return 2

    target_path = Path(args.path)
    if not target_path.is_file():
        print(f"Error: file not found: {target_path}", file=sys.stderr)
        return 2

    try:
        code = target_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Error reading {target_path}: {exc}", file=sys.stderr)
        return 2

    if not code.strip():
        print(f"Error: input file is empty: {target_path}", file=sys.stderr)
        return 2

    cfg = get_settings()
    if len(code) > cfg.max_code_chars:
        print(
            f"Error: input exceeds MAX_CODE_CHARS ({len(code)} > {cfg.max_code_chars}).",
            file=sys.stderr,
        )
        return 2

    mode = args.mode
    if mode is None:
        mode = "diff" if target_path.suffix.lower() in {".patch", ".diff"} else "code"

    print(
        f"Reviewing {target_path.name} (mode={mode}, language={args.language})...",
        file=sys.stderr,
    )

    # Lazy import of app.agent.orchestrator to avoid eager circular imports
    from app.agent.orchestrator import run_review_sync

    req = ReviewRequest(
        code=code,
        filename=target_path.name,
        language=args.language,
        mode=mode,
    )
    try:
        result = run_review_sync(req, settings=cfg)
    except Exception as exc:
        print(f"Error during review: {exc}", file=sys.stderr)
        return 2

    for warn in result.warnings:
        print(f"Warning: {warn}", file=sys.stderr)

    if args.format == "json":
        rendered = json.dumps(result.model_dump(), indent=2) + "\n"
    elif args.format == "md":
        rendered = to_markdown(result, filename=target_path.name)
    else:
        rendered = json.dumps(to_sarif(result, filename=target_path.name), indent=2) + "\n"

    if args.output:
        try:
            Path(args.output).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"Error writing output file {args.output}: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(rendered)

    return 1 if _should_fail(result.findings, args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main())
