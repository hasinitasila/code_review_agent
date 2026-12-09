from app.agent.orchestrator import run_review_with_trace
from app.context import (
    build_project_context,
    build_single_file_context,
    classify_file_role,
    extract_file_symbols,
    get_specialist_context,
    get_verifier_finding_context,
)
from app.llm.base import LLMClient
from app.llm.mock_client import MockLLMClient
from app.schemas import ReviewRequest


def test_symbol_index_python_and_js() -> None:
    py_code = (
        "from db import fetch_user\n\n"
        "@app.get('/users')\n"
        "def list_users(limit: int = 10):\n"
        '    """Return active users."""\n'
        "    return fetch_user(limit)\n\n"
        "class UserService:\n"
        "    def run(self):\n"
        "        return list_users()\n"
    )
    py_idx = extract_file_symbols(py_code, filename="routes.py", language="python")
    assert "db" in py_idx.imports
    fn = next(s for s in py_idx.symbols if s.name == "list_users")
    assert fn.signature == "def list_users(limit)"
    assert fn.docstring == "Return active users."
    assert fn.route_hint == "GET /users"
    assert "fetch_user" in fn.calls
    assert fn.start_line == 4 and fn.end_line == 6

    js_code = (
        "import { mount } from './render.js';\n"
        "export function handleComment(el, text) {\n"
        "  return mount(el, text);\n"
        "}\n"
    )
    js_idx = extract_file_symbols(js_code, filename="controller.js", language="javascript")
    assert "./render.js" in js_idx.imports
    assert "handleComment" in js_idx.exports
    assert any(s.name == "handleComment" and "mount" in s.calls for s in js_idx.symbols)


def test_role_classification_import_graph_and_size_caps() -> None:
    files = [
        {"path": "README.md", "content": "A" * 3000, "language": "other"},
        {"path": "requirements.txt", "content": "fastapi==0.115.0\nsqlite3\n", "language": "other"},
        {
            "path": "api/routes.py",
            "content": "from db.users import find_user\n@app.get('/u')\ndef get_u(name):\n    return find_user(name)\n",
            "language": "python",
        },
        {
            "path": "db/users.py",
            "content": "import sqlite3\ndef find_user(name):\n    return name\n",
            "language": "python",
        },
        {"path": "auth/jwt_helper.py", "content": "def verify_token(t):\n    return True\n", "language": "python"},
        {"path": "ui/Card.jsx", "content": "import React from 'react';\nexport function Card() { return null; }\n", "language": "javascript"},
        {"path": "config/settings.py", "content": "DEBUG = False\n", "language": "python"},
        {"path": "tests/test_routes.py", "content": "def test_ok():\n    assert True\n", "language": "python"},
    ]
    ctx = build_project_context(files, context_max_chars=500)
    assert len(ctx.readme_excerpt) == 1500
    assert "fastapi" in ctx.dependencies
    assert ctx.roles["api/routes.py"] == "api"
    assert ctx.roles["db/users.py"] == "db"
    assert ctx.roles["auth/jwt_helper.py"] == "auth"
    assert ctx.roles["ui/Card.jsx"] == "ui"
    assert ctx.roles["config/settings.py"] == "config"
    assert ctx.roles["tests/test_routes.py"] == "tests"
    assert "db/users.py" in ctx.import_graph["api/routes.py"]
    assert len(ctx.project_brief) <= 300

    spec_ctx = get_specialist_context(ctx, "api/routes.py")
    assert len(spec_ctx) <= 500
    assert "Project brief:" in spec_ctx
    assert "Imported local signatures:" in spec_ctx
    assert "def find_user(name)" in spec_ctx

    fn_ctx = get_verifier_finding_context(ctx, "db/users.py", 2, 3)
    assert len(fn_ctx) <= 400
    assert "def find_user(name)" in fn_ctx
    assert "Callers:" in fn_ctx and "get_u" in fn_ctx


def test_context_injected_in_prompts_trace_event_and_single_file_fallback() -> None:
    recorded_prompts: list[str] = []

    class _PromptCaptureClient(LLMClient):
        provider_name = "mock"
        model_name = "capture-stub"

        def __init__(self) -> None:
            self._delegate = MockLLMClient(delay_seconds=0.0)

        def generate_text(self, system: str, prompt: str) -> str:
            return self._delegate.generate_text(system, prompt)

        def generate_json(self, system: str, prompt: str, schema):
            recorded_prompts.append(prompt)
            return self._delegate.generate_json(system, prompt, schema)

    # Single-file fallback
    res, trace = run_review_with_trace(
        ReviewRequest(
            code="def compute(x):\n    return eval(x)\n",
            filename="calc.py",
            language="python",
        ),
        llm_client=_PromptCaptureClient(),
    )
    assert any(
        evt.type == "thinking" and "Built project context" in evt.message
        for evt in trace
    )
    assert any("Symbol outline:" in p and "def compute(x)" in p for p in recorded_prompts)
    assert all("Project brief:" not in p for p in recorded_prompts)

    # Batch project context injection
    recorded_prompts.clear()
    batch_files = [
        {"path": "routes.py", "content": "from db import run_q\ndef ep(u):\n    return run_q(u)\n", "language": "python"},
        {"path": "db.py", "content": "def run_q(u):\n    return eval(u)\n", "language": "python"},
    ]
    ctx = build_project_context(batch_files)
    _, batch_trace = run_review_with_trace(
        ReviewRequest(code=batch_files[0]["content"], filename="routes.py", language="python"),
        llm_client=_PromptCaptureClient(),
        project_context=ctx,
    )
    assert any("Built project context" in e.message for e in batch_trace)
    assert any("Project brief:" in p and "def run_q(u)" in p for p in recorded_prompts)
