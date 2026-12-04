from pathlib import Path

from app.tools.diff_parser import (
    parse_code_or_diff,
    parse_unified_diff,
    rebuild_changed_code_with_context,
)

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


def test_parse_unified_diff_tracks_new_line_numbers() -> None:
    diff_text = (SAMPLES_DIR / "sample_diff.patch").read_text(encoding="utf-8")
    parsed = parse_unified_diff(diff_text)

    assert len(parsed["files"]) == 1
    file_entry = parsed["files"][0]
    assert file_entry["new_path"] == "app/users.py"
    assert len(file_entry["hunks"]) == 1

    added = file_entry["hunks"][0]["added_lines"]
    added_numbers = [item["line_number"] for item in added]
    assert 3 in added_numbers
    assert any("DEFAULT_TOKEN" in item["content"] for item in added)
    assert any("eval(expr)" in item["content"] for item in added)


def test_rebuild_changed_code_with_context() -> None:
    diff_text = (SAMPLES_DIR / "sample_diff.patch").read_text(encoding="utf-8")
    parsed = parse_unified_diff(diff_text)
    rebuilt = rebuild_changed_code_with_context(parsed, context_lines=2)

    assert len(rebuilt) == 1
    assert rebuilt[0]["filename"] == "app/users.py"
    assert len(rebuilt[0]["added_line_numbers"]) >= 5
    assert "DEFAULT_TOKEN" in rebuilt[0]["code"]
    assert "+" in rebuilt[0]["hunks"][0]["annotated_code"]


def test_parse_code_mode_treats_plain_text_as_one_file() -> None:
    code = "def hello():\n    return 'world'\n"
    parsed = parse_code_or_diff(code, mode="code", filename="hello.py")

    assert parsed["mode"] == "code"
    assert len(parsed["files"]) == 1
    assert parsed["files"][0]["new_path"] == "hello.py"
    assert parsed["rebuilt_files"][0]["added_line_numbers"] == [1, 2]
