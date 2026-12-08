import ast
import json
import re
import time
from typing import Any, TypeVar

from pydantic import BaseModel

from app.agent.prompts import (
    PlanReason,
    ReviewPlan,
    SpecialistFindingItem,
    SpecialistTurn,
    VerifiedFindingItem,
    VerifierOutput,
)
from app.agent.dedup import merge_duplicate_findings
from app.llm.base import LLMClient, LLMError, LLMResponseError
from app.schemas import Category, Finding, ReviewResult

T = TypeVar("T", bound=BaseModel)

_CODE_BLOCK_RE = re.compile(
    r'<<<UNTRUSTED_CODE[^>]*start_line=(\d+)[^>]*>>>\n(.*?)\n<<<END_UNTRUSTED_CODE>>>',
    flags=re.DOTALL,
)
_SQL_KW_RE = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", flags=re.IGNORECASE)
_SECRET_NAME_RE = re.compile(r"(password|passwd|secret|api_key|token)", flags=re.IGNORECASE)


def _extract_code_blocks(prompt: str) -> list[tuple[int, str]]:
    blocks: list[tuple[int, str]] = []
    for match in _CODE_BLOCK_RE.finditer(prompt):
        start_line = int(match.group(1))
        blocks.append((start_line, match.group(2)))
    return blocks


def _strip_comments(line: str) -> str:
    """Remove Python # comments outside obvious string quotes for regex fallback."""
    stripped = line.lstrip()
    if stripped.startswith("#"):
        return ""
    return line


def _scan_security(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    seen_lines: set[int] = set()

    try:
        tree = ast.parse(code)
    except SyntaxError:
        tree = None

    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("eval", "exec"):
                    ln = start_line + node.lineno - 1
                    seen_lines.add(ln)
                    items.append(
                        SpecialistFindingItem(
                            category="security",
                            severity="high",
                            title=f"Unsafe use of {node.func.id}() on dynamic input",
                            description=(
                                f"Calling {node.func.id}() executes arbitrary Python code and exposes "
                                "the application to remote code execution if input is untrusted."
                            ),
                            line_start=ln,
                            line_end=ln,
                            suggestion="Replace eval()/exec() with ast.literal_eval() or explicit parsing.",
                            fixed_code="ast.literal_eval(expression)",
                        )
                    )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and _SECRET_NAME_RE.search(target.id):
                        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and node.value.value:
                            ln = start_line + node.lineno - 1
                            seen_lines.add(ln)
                            items.append(
                                SpecialistFindingItem(
                                    category="security",
                                    severity="high",
                                    title=f"Hardcoded secret in '{target.id}'",
                                    description=(
                                        f"'{target.id}' is assigned a hardcoded string literal, risking credential "
                                        "exposure in source control."
                                    ),
                                    line_start=ln,
                                    line_end=ln,
                                    suggestion="Load secrets from environment variables or a secret manager.",
                                    fixed_code=f'{target.id} = os.environ["{target.id.upper()}"]',
                                )
                            )
            elif isinstance(node, ast.JoinedStr):
                raw_seg = ast.get_source_segment(code, node) or ""
                if _SQL_KW_RE.search(raw_seg):
                    ln = start_line + node.lineno - 1
                    seen_lines.add(ln)
                    items.append(
                        SpecialistFindingItem(
                            category="security",
                            severity="high",
                            title="SQL query built via f-string interpolation",
                            description=(
                                "Interpolating variables directly into a SQL statement enables SQL injection attacks."
                            ),
                            line_start=ln,
                            line_end=ln,
                            suggestion="Use parameterized SQL placeholders (?) instead of f-string interpolation.",
                            fixed_code='cursor.execute("SELECT ... WHERE username = ?", (username,))',
                        )
                    )
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
                raw_seg = ast.get_source_segment(code, node) or ""
                if _SQL_KW_RE.search(raw_seg):
                    ln = start_line + node.lineno - 1
                    seen_lines.add(ln)
                    items.append(
                        SpecialistFindingItem(
                            category="security",
                            severity="high",
                            title="SQL query built via % string formatting",
                            description="Using % formatting to build SQL queries exposes the query to SQL injection.",
                            line_start=ln,
                            line_end=ln,
                            suggestion="Pass parameters as a tuple to cursor.execute().",
                        )
                    )
        return items

    for offset, raw_line in enumerate(code.splitlines()):
        clean_line = _strip_comments(raw_line)
        ln = start_line + offset
        if re.search(r"\b(eval|exec)\s*\(", clean_line) and ln not in seen_lines:
            items.append(
                SpecialistFindingItem(
                    category="security",
                    severity="high",
                    title="Unsafe dynamic code execution",
                    description="Detected eval()/exec() call which can execute arbitrary code.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Avoid eval()/exec() and use safe structured parsing.",
                )
            )
    return items


def _scan_bugs(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        err_line = start_line + (exc.lineno or 1) - 1
        return [
            SpecialistFindingItem(
                category="bug",
                severity="high",
                title=f"SyntaxError: {exc.msg or 'invalid syntax'}",
                description=f"Code cannot be parsed near line {err_line}.",
                line_start=err_line,
                line_end=err_line,
                suggestion="Fix the syntax error near this line.",
            )
        ]

    with_open_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.With):
            for witem in node.items:
                if (
                    isinstance(witem.context_expr, ast.Call)
                    and isinstance(witem.context_expr.func, ast.Name)
                    and witem.context_expr.func.id == "open"
                ):
                    with_open_lines.add(witem.context_expr.lineno)

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            ln = start_line + node.lineno - 1
            items.append(
                SpecialistFindingItem(
                    category="bug",
                    severity="medium",
                    title="Bare except clause catches system-exiting exceptions",
                    description=(
                        "Using a bare 'except:' catches KeyboardInterrupt and SystemExit alongside "
                        "runtime errors, hiding failures."
                    ),
                    line_start=ln,
                    line_end=ln,
                    suggestion="Catch specific exception types such as OSError or ValueError.",
                    fixed_code="except Exception as exc:",
                )
            )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    ln = start_line + node.lineno - 1
                    items.append(
                        SpecialistFindingItem(
                            category="bug",
                            severity="medium",
                            title=f"Mutable default argument in '{node.name}'",
                            description=(
                                "Default mutable objects are shared across all calls to this function, "
                                "causing subtle state leakage between invocations."
                            ),
                            line_start=ln,
                            line_end=ln,
                            suggestion="Default to None and initialize a new collection inside the function body.",
                            fixed_code=f"def {node.name}(..., items=None):\n    if items is None:\n        items = []",
                        )
                    )
                    break
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "open"
            and node.lineno not in with_open_lines
        ):
            ln = start_line + node.lineno - 1
            items.append(
                SpecialistFindingItem(
                    category="bug",
                    severity="medium",
                    title="File opened without context manager or error handling",
                    description=(
                        "Calling open() outside a 'with' block risks leaking file descriptors if an "
                        "exception occurs before close()."
                    ),
                    line_start=ln,
                    line_end=ln,
                    suggestion="Wrap file access in 'with open(...) as handle:' and handle OSError.",
                    fixed_code='with open(path, "r", encoding="utf-8") as handle:\n    return handle.read()',
                )
            )

    return items


def _scan_performance(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return items

    reported_outer: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.AsyncFor)):
            for child in ast.walk(node):
                if child is not node and isinstance(child, (ast.For, ast.AsyncFor)):
                    if node.lineno in reported_outer:
                        continue
                    reported_outer.add(node.lineno)
                    ln_start = start_line + node.lineno - 1
                    ln_end = start_line + (getattr(child, "end_lineno", None) or child.lineno) - 1
                    items.append(
                        SpecialistFindingItem(
                            category="performance",
                            severity="medium",
                            title="Nested loop causes quadratic O(n * m) lookup",
                            description=(
                                "Iterating over a collection inside another loop performs repeated linear scans "
                                "and degrades as input size grows."
                            ),
                            line_start=ln_start,
                            line_end=ln_end,
                            suggestion="Precompute a set or dict lookup before the outer loop.",
                            fixed_code="blocked_set = set(blocked_ids)\nreturn [o for o in orders if o['id'] in blocked_set]",
                        )
                    )
                    break
    return items


def _scan_style(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return items

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(node, "end_lineno", None) or node.lineno
            length = end_ln - node.lineno + 1
            if length > 30:
                ln = start_line + node.lineno - 1
                items.append(
                    SpecialistFindingItem(
                        category="style",
                        severity="low",
                        title=f"Function '{node.name}' is too long ({length} lines)",
                        description=(
                            f"'{node.name}' spans {length} lines and combines multiple responsibilities, "
                            "making it harder to read and test."
                        ),
                        line_start=ln,
                        line_end=start_line + end_ln - 1,
                        suggestion="Extract cohesive helper functions for validation, filtering, and formatting.",
                    )
                )
    return items


def _detect_prompt_language(prompt: str) -> str:
    match = re.search(r"File:\s*.*?\(language:\s*([^)]+)\)", prompt)
    if match:
        return match.group(1).strip().lower()
    return "python"


# NOTE: Mock heuristics below are deterministic offline approximations for demos/tests,
# not a real LLM. They provide basic JS/TS coverage alongside Python AST heuristics.
def _scan_js_ts_security_mock(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    for offset, raw_line in enumerate(code.splitlines()):
        stripped = raw_line.lstrip()
        if stripped.startswith("//"):
            continue
        ln = start_line + offset
        if re.search(r"\b(eval|Function)\s*\(", raw_line):
            items.append(
                SpecialistFindingItem(
                    category="security",
                    severity="high",
                    title="Unsafe dynamic code execution (eval/Function)",
                    description="Executing strings via eval() or new Function() enables arbitrary code execution.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Replace eval()/new Function() with JSON.parse() or explicit logic.",
                    fixed_code="JSON.parse(input)",
                )
            )
        elif re.search(r"\.innerHTML\s*=|\bdocument\.write\s*\(", raw_line):
            items.append(
                SpecialistFindingItem(
                    category="security",
                    severity="high",
                    title="Potential DOM XSS via innerHTML / document.write",
                    description="Assigning untrusted content to innerHTML or document.write() can execute injected scripts.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Use textContent or sanitize HTML before inserting into the DOM.",
                    fixed_code="element.textContent = userInput",
                )
            )
    return items


def _scan_js_ts_bugs_mock(start_line: int, code: str, language: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    lines = code.splitlines()
    for offset, raw_line in enumerate(lines):
        stripped = raw_line.lstrip()
        if stripped.startswith("//"):
            continue
        ln = start_line + offset
        if re.search(r"[^=!]==[^=]", raw_line):
            items.append(
                SpecialistFindingItem(
                    category="bug",
                    severity="medium",
                    title="Loose equality (==) can cause unexpected type coercion",
                    description="Using '==' performs implicit type coercion; prefer strict '==='.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Replace '==' with strict equality '==='.",
                )
            )
        if re.search(r"\basync\s+function\b", raw_line):
            # Look ahead a few lines for fetch( or axios. without await
            window = "\n".join(lines[offset : min(len(lines), offset + 6)])
            if re.search(r"\b(fetch|axios\.\w+)\s*\(", window) and "await" not in window:
                items.append(
                    SpecialistFindingItem(
                        category="bug",
                        severity="medium",
                        title="Async function calls Promise-returning API without await",
                        description="Calling fetch() or axios without await may return an unresolved Promise or miss errors.",
                        line_start=ln,
                        line_end=ln,
                        suggestion="Await the Promise and handle rejection with try/catch.",
                    )
                )
        if language == "typescript" and re.search(r"\bas\s+any\b|:\s*any\b", raw_line):
            items.append(
                SpecialistFindingItem(
                    category="bug",
                    severity="medium",
                    title="Unsafe 'any' type bypasses TypeScript type safety",
                    description="Using 'any' disables compile-time type checking and can hide runtime errors.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Replace 'any' with a specific interface or 'unknown' with type narrowing.",
                )
            )
        if language == "typescript" and re.search(r"\w+!\.", raw_line):
            items.append(
                SpecialistFindingItem(
                    category="bug",
                    severity="medium",
                    title="Non-null assertion (!.) risks runtime TypeError",
                    description="Asserting non-null with '!.' suppresses null checks and can throw at runtime.",
                    line_start=ln,
                    line_end=ln,
                    suggestion="Guard against null/undefined or use optional chaining ('?.').",
                )
            )
    return items


def _scan_js_ts_performance_mock(start_line: int, code: str) -> list[SpecialistFindingItem]:
    items: list[SpecialistFindingItem] = []
    lines = code.splitlines()
    for offset, raw_line in enumerate(lines):
        if re.search(r"\bfor\s*\(", raw_line):
            lookahead = "\n".join(lines[offset + 1 : min(len(lines), offset + 8)])
            if re.search(r"\bfor\s*\(", lookahead):
                ln = start_line + offset
                items.append(
                    SpecialistFindingItem(
                        category="performance",
                        severity="medium",
                        title="Nested loop causes quadratic O(n * m) scan",
                        description="Nested loops iterate repeatedly over collections and degrade as input grows.",
                        line_start=ln,
                        line_end=min(start_line + len(lines) - 1, ln + 4),
                        suggestion="Precompute a Set or Map for O(1) lookups.",
                    )
                )
                break
    return items


class MockLLMClient(LLMClient):
    """Pattern-aware mock LLM client for offline demos and testing without an API key."""

    provider_name = "mock"
    model_name = "mock-reviewer-v1"

    def __init__(
        self,
        delay_seconds: float = 0.25,
        fail_agents: list[str] | set[str] | None = None,
    ) -> None:
        self._delay_seconds = delay_seconds
        self._fail_agents = {a.strip().lower() for a in (fail_agents or []) if a.strip()}

    def _maybe_simulate_failure(self, role: str) -> None:
        if role in self._fail_agents:
            raise LLMError(
                f"Mock simulated 503 failure for '{role}'.",
                status_code=503,
            )

    def generate_text(self, system: str, prompt: str) -> str:
        time.sleep(max(0.5, self._delay_seconds))
        preview = " ".join(prompt.strip().split())[:80]
        return f'[Mock Mode] Ready to review code. Received prompt: "{preview}"'

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        time.sleep(self._delay_seconds)

        if schema is ReviewPlan or issubclass(schema, ReviewPlan):
            self._maybe_simulate_failure("planner")
            return schema.model_validate(self._mock_plan(prompt).model_dump())

        if schema is SpecialistTurn or issubclass(schema, SpecialistTurn):
            cat_match = re.search(r"'(\w+)' Specialist", system)
            category = cat_match.group(1) if cat_match else "bug"
            self._maybe_simulate_failure(category)
            return schema.model_validate(self._mock_specialist(system, prompt).model_dump())

        if schema is VerifierOutput or issubclass(schema, VerifierOutput):
            self._maybe_simulate_failure("verifier")
            return schema.model_validate(self._mock_verifier(prompt).model_dump())

        if schema is ReviewResult or issubclass(schema, ReviewResult):
            return schema.model_validate(
                ReviewResult(
                    findings=[],
                    summary="[Mock Mode] Use run_review() for full agentic review results.",
                ).model_dump()
            )

        raise LLMResponseError(
            f"MockLLMClient does not support schema {schema.__name__}."
        )

    def _mock_plan(self, prompt: str) -> ReviewPlan:
        chunk_count = 1
        chunks_match = re.search(r"Chunks:\s*(\[.*?\])\n", prompt, flags=re.DOTALL)
        if chunks_match:
            try:
                parsed_chunks = json.loads(chunks_match.group(1))
                chunk_count = max(1, len(parsed_chunks))
            except json.JSONDecodeError:
                chunk_count = 1

        return ReviewPlan(
            specialists=["bug", "security", "performance", "style"],
            chunk_indices=list(range(chunk_count)),
            reasons=[
                PlanReason(
                    target="bug",
                    reason="Check control flow, defaults, error handling, and resource management.",
                ),
                PlanReason(
                    target="security",
                    reason="Audit input handling, secrets, and dynamic execution sinks.",
                ),
                PlanReason(
                    target="performance",
                    reason="Inspect loops and membership lookups for scaling bottlenecks.",
                ),
                PlanReason(
                    target="style",
                    reason="Review imports, function length, and maintainability.",
                ),
            ],
            reasoning=(
                f"Planning review across {chunk_count} chunk(s) with all four specialists "
                "based on observed code metrics and static analysis signals."
            ),
        )

    def _mock_specialist(self, system: str, prompt: str) -> SpecialistTurn:
        cat_match = re.search(r"'(\w+)' Specialist", system)
        category: Category = cat_match.group(1) if cat_match else "bug"  # type: ignore[assignment]
        lang = _detect_prompt_language(prompt)
        blocks = _extract_code_blocks(prompt)

        findings: list[SpecialistFindingItem] = []
        for start_line, code_text in blocks:
            if lang in ("javascript", "typescript"):
                if category == "security":
                    findings.extend(_scan_js_ts_security_mock(start_line, code_text))
                elif category == "bug":
                    findings.extend(_scan_js_ts_bugs_mock(start_line, code_text, lang))
                elif category == "performance":
                    findings.extend(_scan_js_ts_performance_mock(start_line, code_text))
            else:
                if category == "security":
                    findings.extend(_scan_security(start_line, code_text))
                elif category == "bug":
                    findings.extend(_scan_bugs(start_line, code_text))
                elif category == "performance":
                    findings.extend(_scan_performance(start_line, code_text))
                elif category == "style":
                    findings.extend(_scan_style(start_line, code_text))

        return SpecialistTurn(
            action="final",
            thinking=(
                f"Analyzed {len(blocks)} untrusted code block(s) for {category} patterns; "
                f"found {len(findings)} candidate issue(s)."
            ),
            findings=findings,
        )

    def _mock_verifier(self, prompt: str) -> VerifierOutput:
        marker = "Candidate findings ("
        candidates: list[Finding] = []
        idx = prompt.find(marker)
        if idx != -1:
            bracket_start = prompt.find("[", idx)
            end_marker = prompt.rfind("\n\nReturn JSON")
            if bracket_start != -1 and end_marker != -1:
                raw_json = prompt[bracket_start:end_marker].strip()
                try:
                    raw_list = json.loads(raw_json)
                    candidates = [Finding.model_validate(item) for item in raw_list]
                except Exception:
                    candidates = []

        merged, merged_count = merge_duplicate_findings(candidates)
        verified_items = [
            VerifiedFindingItem(**item.model_dump()) for item in merged
        ]

        if not verified_items:
            summary = (
                "Static checks and specialist agents completed with no actionable issues found. "
                "The reviewed code follows safe and maintainable patterns."
            )
        else:
            cats = sorted({item.category for item in verified_items})
            summary = (
                f"Review identified {len(verified_items)} verified issue(s) across "
                f"{', '.join(cats)} after merging {merged_count} duplicate finding(s). "
                "Prioritize high-severity security and bug fixes first before addressing style improvements."
            )

        return VerifierOutput(
            findings=verified_items,
            merged_count=merged_count,
            dropped_count=0,
            dropped_reasons=[],
            summary=summary,
        )
