"""Per-file symbol index extraction for Python (AST) and JS/TS (parser + regex)."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import re

from app.tools.js_ts_parser import scan_js_ts_structure
from app.tools.language import normalize_language

_ROUTE_DECORATOR_RE = re.compile(
    r"(?:app|router|bp)\.(get|post|put|delete|patch|route)\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_JS_IMPORT_RE = re.compile(
    r"(?:import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]|require\(\s*['\"]([^'\"]+)['\"]\s*\))"
)
_JS_EXPORT_RE = re.compile(
    r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var)\s+([A-Za-z_$]\w*)"
)
_JS_CALL_RE = re.compile(r"\b([A-Za-z_$]\w*)\s*\(")
_JS_CALL_KEYWORDS = {"if", "for", "while", "switch", "catch", "function", "return", "typeof"}


@dataclass
class SymbolInfo:
    """Metadata for a single function, method, or class symbol."""

    kind: str
    name: str
    signature: str
    start_line: int
    end_line: int
    docstring: str | None = None
    calls: list[str] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)
    route_hint: str | None = None


@dataclass
class FileSymbolIndex:
    """Extracted symbol outline, imports, and exports for one source file."""

    path: str
    language: str
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)


def _py_call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _py_decorator_text(dec: ast.expr) -> str:
    try:
        return ast.unparse(dec)
    except Exception:
        return "decorator"


def _py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases) if node.bases else ""
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    args = [a.arg for a in node.args.posonlyargs] + [a.arg for a in node.args.args]
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    return f"{prefix}{node.name}({', '.join(args)})"


def _extract_python_symbols(code: str, path: str) -> FileSymbolIndex:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return FileSymbolIndex(path=path, language="python")

    imports: list[str] = []
    symbols: list[SymbolInfo] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in imports:
                    imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod and mod not in imports:
                imports.append(mod)
            elif not mod:
                for alias in node.names:
                    if alias.name not in imports:
                        imports.append(alias.name)

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        doc = ast.get_docstring(node)
        first_doc = doc.splitlines()[0].strip() if doc else None
        decorators = [_py_decorator_text(d) for d in getattr(node, "decorator_list", [])]
        route_hint: str | None = None
        for dec_text in decorators:
            m = _ROUTE_DECORATOR_RE.search(dec_text)
            if m:
                route_hint = f"{m.group(1).upper()} {m.group(2)}"
                break

        calls: list[str] = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                cname = _py_call_name(sub.func)
                if cname and cname not in calls:
                    calls.append(cname)

        symbols.append(
            SymbolInfo(
                kind="class" if isinstance(node, ast.ClassDef) else "function",
                name=node.name,
                signature=_py_signature(node),
                start_line=node.lineno,
                end_line=getattr(node, "end_lineno", None) or node.lineno,
                docstring=first_doc,
                calls=calls,
                decorators=decorators,
                route_hint=route_hint,
            )
        )

    symbols.sort(key=lambda s: (s.start_line, s.name))
    return FileSymbolIndex(
        path=path,
        language="python",
        symbols=symbols,
        imports=imports,
    )


def _extract_js_ts_symbols(code: str, path: str, language: str) -> FileSymbolIndex:
    lines = code.splitlines()
    imports: list[str] = []
    for m in _JS_IMPORT_RE.finditer(code):
        mod = m.group(1) or m.group(2)
        if mod and mod not in imports:
            imports.append(mod)

    exports: list[str] = []
    for m in _JS_EXPORT_RE.finditer(code):
        if m.group(1) not in exports:
            exports.append(m.group(1))

    scanned = scan_js_ts_structure(code)
    symbols: list[SymbolInfo] = []
    for fn in scanned.get("functions", []):
        s_line = int(fn["start_line"])
        e_line = int(fn["end_line"])
        sig_line = lines[s_line - 1].strip() if 1 <= s_line <= len(lines) else fn["name"]
        sig_clean = sig_line.rstrip("{").strip()[:120]
        body = "\n".join(lines[max(0, s_line - 1) : min(len(lines), e_line)])
        calls = [
            c
            for c in dict.fromkeys(_JS_CALL_RE.findall(body))
            if c not in _JS_CALL_KEYWORDS and c != fn["name"]
        ]
        symbols.append(
            SymbolInfo(
                kind="function",
                name=str(fn["name"]),
                signature=sig_clean,
                start_line=s_line,
                end_line=e_line,
                calls=calls,
            )
        )

    return FileSymbolIndex(
        path=path,
        language=language,
        symbols=symbols,
        imports=imports,
        exports=exports,
    )


def extract_file_symbols(
    code: str,
    *,
    filename: str = "snippet.py",
    language: str = "python",
) -> FileSymbolIndex:
    """Extract symbols, imports, and call hints for Python or JS/TS source code."""
    norm = normalize_language(language)
    if norm == "python":
        return _extract_python_symbols(code, filename)
    if norm in ("javascript", "typescript"):
        return _extract_js_ts_symbols(code, filename, norm)
    return FileSymbolIndex(path=filename, language=norm or "other")
