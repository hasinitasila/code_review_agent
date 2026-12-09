"""Project-level context, role classification, import graph, and progressive injection."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from app.context.symbols import FileSymbolIndex, SymbolInfo, extract_file_symbols
from app.tools.language import resolve_language

_MAX_README_CHARS = 1500
_MAX_BRIEF_CHARS = 300
_MAX_IMPORTED_SIGS_CHARS = 600
_MAX_VERIFIER_FUNC_CHARS = 400
_MAX_TREE_PATHS = 30


@dataclass
class ProjectContext:
    """In-memory structural context across reviewed files (or a single file)."""

    is_batch: bool
    file_tree: list[str] = field(default_factory=list)
    readme_excerpt: str = ""
    dependencies: list[str] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)
    symbol_indices: dict[str, FileSymbolIndex] = field(default_factory=dict)
    import_graph: dict[str, list[str]] = field(default_factory=dict)
    project_brief: str = ""
    context_max_chars: int = 2500


def classify_file_role(path: str, symbol_index: FileSymbolIndex) -> str:
    """Classify a file into api|auth|db|ui|config|tests|util using path, imports, and decorators."""
    lower_path = path.lower()
    name = Path(lower_path).name
    joined_imports = " ".join(symbol_index.imports).lower()
    joined_decs = " ".join(
        d for sym in symbol_index.symbols for d in sym.decorators
    ).lower()
    has_routes = any(sym.route_hint for sym in symbol_index.symbols)

    if (
        name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or ".spec." in name
        or "/tests/" in f"/{lower_path}"
    ):
        return "tests"

    if any(
        kw in lower_path or kw in joined_imports
        for kw in ("auth", "oauth", "jwt", "session", "login", "token", "password")
    ):
        return "auth"

    if has_routes or any(
        kw in lower_path or kw in joined_imports or kw in joined_decs
        for kw in ("fastapi", "flask", "router", "endpoint", "route", "api", "controller")
    ):
        return "api"

    if any(
        kw in lower_path or kw in joined_imports
        for kw in ("sqlite", "sqlalchemy", "psycopg", "pymongo", "database", "db", "storage", "repo", "model")
    ):
        return "db"

    if lower_path.endswith((".jsx", ".tsx", ".css", ".html")) or any(
        kw in lower_path or kw in joined_imports
        for kw in ("react", "component", "/ui/", "view", "page")
    ):
        return "ui"

    if any(
        kw in name
        for kw in ("config", "settings", ".env", "pyproject", "package.json", "requirements")
    ):
        return "config"

    return "util"


def _parse_dependencies(files: list[dict[str, Any]]) -> list[str]:
    deps: list[str] = []
    for f in files:
        name = Path(str(f.get("path") or "")).name.lower()
        content = str(f.get("content") or "")
        if name.startswith("requirements") and name.endswith(".txt"):
            for line in content.splitlines():
                cleaned = line.split("#")[0].strip()
                if cleaned:
                    pkg = re.split(r"[=<>!~\[;]", cleaned, maxsplit=1)[0].strip()
                    if pkg and pkg not in deps:
                        deps.append(pkg)
        elif name == "package.json":
            try:
                data = json.loads(content)
                for sec in ("dependencies", "devDependencies"):
                    for pkg in (data.get(sec) or {}).keys():
                        if pkg not in deps:
                            deps.append(str(pkg))
            except json.JSONDecodeError:
                pass
        elif name == "pyproject.toml":
            for m in re.finditer(r"^\s*['\"]([A-Za-z0-9_.-]+)", content, re.MULTILINE):
                pkg = m.group(1)
                if pkg not in deps:
                    deps.append(pkg)
    return deps[:30]


def _resolve_local_import(imp: str, all_paths: list[str]) -> str | None:
    norm_imp = imp.strip().lstrip("./")
    if not norm_imp:
        return None
    dotted = norm_imp.replace(".", "/")
    imp_stem = Path(norm_imp).stem
    for candidate in all_paths:
        cand_no_ext = str(Path(candidate).with_suffix("")).replace("\\", "/")
        if cand_no_ext == dotted or cand_no_ext.endswith(f"/{dotted}"):
            return candidate
        if Path(candidate).stem == imp_stem and imp_stem not in {"index", "__init__"}:
            return candidate
    return None


def build_project_context(
    files: list[dict[str, Any]],
    *,
    context_max_chars: int = 2500,
) -> ProjectContext:
    """Build in-memory project context once for a batch of files."""
    paths = [str(f.get("path") or "snippet.py") for f in files]
    readme_excerpt = ""
    for f in files:
        if Path(str(f.get("path") or "")).name.lower().startswith("readme"):
            readme_excerpt = str(f.get("content") or "").strip()[:_MAX_README_CHARS]
            break

    deps = _parse_dependencies(files)
    symbol_indices: dict[str, FileSymbolIndex] = {}
    roles: dict[str, str] = {}

    for f in files:
        path = str(f.get("path") or "snippet.py")
        content = str(f.get("content") or "")
        lang = resolve_language(
            filename=path,
            code=content,
            explicit_language=f.get("language"),
        )
        idx = extract_file_symbols(content, filename=path, language=lang)
        symbol_indices[path] = idx
        roles[path] = classify_file_role(path, idx)

    import_graph: dict[str, list[str]] = {}
    for path, idx in symbol_indices.items():
        edges: list[str] = []
        for imp in idx.imports:
            target = _resolve_local_import(imp, paths)
            if target and target != path and target not in edges:
                edges.append(target)
        import_graph[path] = edges

    role_summary = ", ".join(f"{p}({roles[p]})" for p in paths[:8])
    deps_str = f" deps={','.join(deps[:8])}" if deps else ""
    brief = f"Batch ({len(paths)} files): {role_summary}.{deps_str}"[:_MAX_BRIEF_CHARS]

    return ProjectContext(
        is_batch=True,
        file_tree=paths[:_MAX_TREE_PATHS],
        readme_excerpt=readme_excerpt,
        dependencies=deps,
        roles=roles,
        symbol_indices=symbol_indices,
        import_graph=import_graph,
        project_brief=brief,
        context_max_chars=context_max_chars,
    )


def build_single_file_context(
    code: str,
    *,
    filename: str = "snippet.py",
    language: str = "python",
    context_max_chars: int = 2500,
) -> ProjectContext:
    """Build lightweight file-only context for single-file reviews."""
    idx = extract_file_symbols(code, filename=filename, language=language)
    role = classify_file_role(filename, idx)
    return ProjectContext(
        is_batch=False,
        file_tree=[filename],
        roles={filename: role},
        symbol_indices={filename: idx},
        import_graph={filename: []},
        project_brief="",
        context_max_chars=context_max_chars,
    )


def _format_symbol_outline(idx: FileSymbolIndex) -> str:
    if not idx.symbols:
        return "none"
    parts = [
        f"L{s.start_line}-{s.end_line}: {s.signature}"
        + (f" [{s.route_hint}]" if s.route_hint else "")
        for s in idx.symbols
    ]
    return "; ".join(parts)


def get_specialist_context(
    ctx: ProjectContext,
    file_path: str,
    *,
    max_chars: int | None = None,
) -> str:
    """Return progressive context for specialist prompts, capped at CONTEXT_MAX_CHARS."""
    limit = max_chars if max_chars is not None else ctx.context_max_chars
    idx = ctx.symbol_indices.get(file_path)
    if idx is None and ctx.symbol_indices:
        idx = next(iter(ctx.symbol_indices.values()))
    role = ctx.roles.get(file_path, "util")

    lines: list[str] = []
    if ctx.is_batch and ctx.project_brief:
        lines.append(f"Project brief: {ctx.project_brief[:_MAX_BRIEF_CHARS]}")
    lines.append(f"File role: {role}")
    if idx is not None:
        if idx.imports:
            lines.append(f"Imports: {', '.join(idx.imports[:15])}")
        lines.append(f"Symbol outline: {_format_symbol_outline(idx)}")

    if ctx.is_batch:
        imported_files = ctx.import_graph.get(file_path, [])
        if imported_files:
            imp_parts: list[str] = []
            for dep_path in imported_files:
                dep_idx = ctx.symbol_indices.get(dep_path)
                if dep_idx and dep_idx.symbols:
                    sigs = ", ".join(s.signature for s in dep_idx.symbols[:8])
                    imp_parts.append(f"{dep_path}: {sigs}")
            if imp_parts:
                joined_imp = " | ".join(imp_parts)[:_MAX_IMPORTED_SIGS_CHARS]
                lines.append(f"Imported local signatures: {joined_imp}")

    return "\n".join(lines)[:limit]


def get_verifier_finding_context(
    ctx: ProjectContext,
    file_path: str,
    line_start: int | None,
    line_end: int | None,
    *,
    max_chars: int = _MAX_VERIFIER_FUNC_CHARS,
) -> str:
    """Return enclosing function plus caller/callee signatures within the reviewed set (<=400 chars)."""
    idx = ctx.symbol_indices.get(file_path)
    if idx is None and ctx.symbol_indices:
        idx = next(iter(ctx.symbol_indices.values()))
    if idx is None or not idx.symbols or line_start is None:
        return ""

    enclosing: SymbolInfo | None = None
    for sym in idx.symbols:
        if sym.start_line <= line_start <= sym.end_line:
            if enclosing is None or (sym.end_line - sym.start_line) <= (
                enclosing.end_line - enclosing.start_line
            ):
                enclosing = sym

    if enclosing is None:
        return ""

    all_syms: list[tuple[str, SymbolInfo]] = [
        (p, s) for p, f_idx in ctx.symbol_indices.items() for s in f_idx.symbols
    ]
    callee_sigs = [
        f"{p}:{s.signature}"
        for p, s in all_syms
        if s.name in enclosing.calls and s.name != enclosing.name
    ][:4]
    caller_sigs = [
        f"{p}:{s.signature}"
        for p, s in all_syms
        if enclosing.name in s.calls and s.name != enclosing.name
    ][:4]

    parts = [f"Enclosing: {enclosing.signature} (L{enclosing.start_line}-{enclosing.end_line})"]
    if caller_sigs:
        parts.append(f"Callers: {', '.join(caller_sigs)}")
    if callee_sigs:
        parts.append(f"Callees: {', '.join(callee_sigs)}")
    return " | ".join(parts)[:max_chars]
