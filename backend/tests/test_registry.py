import json
from pathlib import Path

from app.tools.registry import call_tool, list_tools

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


def test_list_tools_contains_expected_tools() -> None:
    names = {tool["name"] for tool in list_tools()}
    assert names == {
        "run_ruff",
        "run_bandit",
        "chunk_code",
        "parse_diff",
        "get_code_metrics",
    }


def test_call_tool_metrics_and_json_serializable() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    response = call_tool("get_code_metrics", {"code": code, "language": "python"})

    assert response["ok"] is True
    result = response["result"]
    assert result["syntax_valid"] is True
    assert result["function_count"] >= 6
    assert result["longest_function"]["name"] == "process_order_batch"
    assert result["max_nesting_depth"] >= 4
    json.dumps(response)


def test_call_tool_error_handling() -> None:
    unknown = call_tool("nonexistent_tool", {})
    assert unknown["ok"] is False
    assert "Unknown tool" in unknown["error"]

    missing_arg = call_tool("run_ruff", {})
    assert missing_arg["ok"] is False
    assert "Invalid arguments" in missing_arg["error"]

    bad_type = call_tool("chunk_code", ["not", "a", "dict"])  # type: ignore[arg-type]
    assert bad_type["ok"] is False
    assert "JSON object" in bad_type["error"]
