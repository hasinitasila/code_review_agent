import ast
import inspect
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel

from app.tools.chunker import chunk_code
from app.tools.diff_parser import parse_unified_diff
from app.tools.js_ts_parser import scan_js_ts_structure
from app.tools.language import normalize_language
from app.tools.static_analysis import is_python_target, run_bandit, run_ruff

_CONTROL_FLOW_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.Match,
)


def _max_ast_depth(node: ast.AST, current_depth: int = 0) -> int:
    next_depth = current_depth + 1 if isinstance(node, _CONTROL_FLOW_NODES) else current_depth
    max_depth = next_depth
    for child in ast.iter_child_nodes(node):
        max_depth = max(max_depth, _max_ast_depth(child, next_depth))
    return max_depth


def get_code_metrics(
    code: str,
    language: str | None = "python",
) -> dict[str, Any]:
    """Compute structural code metrics (line count, functions, longest function, nesting depth)."""
    lines = code.splitlines()
    line_count = len(lines)
    non_empty = sum(1 for line in lines if line.strip())

    if not code.strip():
        return {
            "line_count": line_count,
            "non_empty_line_count": non_empty,
            "function_count": 0,
            "longest_function": None,
            "max_nesting_depth": 0,
            "syntax_valid": True,
        }

    norm_lang = normalize_language(language)
    if norm_lang in {"javascript", "typescript"}:
        scanned = scan_js_ts_structure(code)
        js_funcs = scanned["functions"]
        longest_js = (
            max(js_funcs, key=lambda fn: fn["line_count"]) if js_funcs else None
        )
        return {
            "line_count": line_count,
            "non_empty_line_count": non_empty,
            "function_count": len(js_funcs),
            "longest_function": longest_js,
            "max_nesting_depth": scanned["max_nesting_depth"],
            "syntax_valid": scanned["syntax_valid"],
        }

    if not is_python_target(filename=None, language=language):
        return {
            "line_count": line_count,
            "non_empty_line_count": non_empty,
            "function_count": 0,
            "longest_function": None,
            "max_nesting_depth": 0,
            "syntax_valid": True,
        }

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {
            "line_count": line_count,
            "non_empty_line_count": non_empty,
            "function_count": 0,
            "longest_function": None,
            "max_nesting_depth": 0,
            "syntax_valid": False,
        }

    functions: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_line = getattr(node, "end_lineno", None) or node.lineno
            fn_lines = (end_line - node.lineno) + 1
            functions.append(
                {
                    "name": node.name,
                    "line_count": fn_lines,
                    "start_line": node.lineno,
                    "end_line": end_line,
                }
            )

    longest = max(functions, key=lambda fn: fn["line_count"]) if functions else None

    return {
        "line_count": line_count,
        "non_empty_line_count": non_empty,
        "function_count": len(functions),
        "longest_function": longest,
        "max_nesting_depth": _max_ast_depth(tree),
        "syntax_valid": True,
    }


@dataclass(frozen=True)
class ToolDefinition:
    """Metadata and callable for a registered agent tool."""

    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., Any]


def _serialize_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _serialize_value(v) for k, v in value.items()}
    return value


TOOL_REGISTRY: dict[str, ToolDefinition] = {
    "run_ruff": ToolDefinition(
        name="run_ruff",
        description="Run Ruff static linter on Python source code and return structured findings.",
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source code to lint."},
                "filename": {"type": "string", "description": "Optional filename (default snippet.py)."},
                "language": {"type": "string", "description": "Optional language name."},
            },
            "required": ["code"],
        },
        func=run_ruff,
    ),
    "run_bandit": ToolDefinition(
        name="run_bandit",
        description="Run Bandit security scanner on Python source code and return structured findings.",
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source code to scan."},
                "filename": {"type": "string", "description": "Optional filename (default snippet.py)."},
                "language": {"type": "string", "description": "Optional language name."},
            },
            "required": ["code"],
        },
        func=run_bandit,
    ),
    "chunk_code": ToolDefinition(
        name="chunk_code",
        description="Split code into reviewable AST or line-block chunks with accurate line offsets.",
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Source code to chunk."},
                "language": {"type": "string", "description": "Language name (default python)."},
                "max_chars": {"type": "integer", "description": "Maximum characters per chunk (default 6000)."},
            },
            "required": ["code"],
        },
        func=chunk_code,
    ),
    "parse_diff": ToolDefinition(
        name="parse_diff",
        description="Parse a unified git diff into files, hunks, and new-file added line numbers.",
        parameters={
            "type": "object",
            "properties": {
                "diff_text": {"type": "string", "description": "Unified diff text."},
            },
            "required": ["diff_text"],
        },
        func=parse_unified_diff,
    ),
    "get_code_metrics": ToolDefinition(
        name="get_code_metrics",
        description="Compute line count, function count, longest function, and max nesting depth using AST.",
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Source code to measure."},
                "language": {"type": "string", "description": "Language name (default python)."},
            },
            "required": ["code"],
        },
        func=get_code_metrics,
    ),
}


def list_tools() -> list[dict[str, Any]]:
    """Return JSON-serializable schemas for all registered tools."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        }
        for tool in TOOL_REGISTRY.values()
    ]


def call_tool(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a registered tool safely and return a JSON-serializable payload."""
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
        return {
            "ok": False,
            "tool": name,
            "error": f"Unknown tool '{name}'. Available tools: {', '.join(TOOL_REGISTRY)}.",
        }

    if args is not None and not isinstance(args, dict):
        return {
            "ok": False,
            "tool": name,
            "error": "Tool arguments must be provided as a JSON object (dict).",
        }

    kwargs = args or {}
    try:
        sig = inspect.signature(tool.func)
        sig.bind(**kwargs)
        raw_result = tool.func(**kwargs)
        return {
            "ok": True,
            "tool": name,
            "result": _serialize_value(raw_result),
        }
    except TypeError as exc:
        return {
            "ok": False,
            "tool": name,
            "error": f"Invalid arguments for '{name}': {exc}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "tool": name,
            "error": f"Tool '{name}' failed: {exc}",
        }
