from app.tools.chunker import chunk_code


def test_small_file_stays_single_chunk() -> None:
    code = "def greet(name: str) -> str:\n    return f'Hello, {name}'\n"
    chunks = chunk_code(code, language="python", max_chars=6000)

    assert len(chunks) == 1
    assert chunks[0]["start_line"] == 1
    assert chunks[0]["end_line"] == 2
    assert chunks[0]["text"] == code


def test_python_ast_chunker_preserves_line_numbers() -> None:
    code = (
        "import os\n\n"
        "def alpha():\n"
        "    value = 1\n"
        "    return value\n\n"
        "class Worker:\n"
        "    def run(self):\n"
        "        return 42\n"
    )
    lines = code.splitlines()
    chunks = chunk_code(code, language="python", max_chars=60)

    assert len(chunks) >= 3
    labels = [c["label"] for c in chunks]
    assert "function:alpha" in labels
    assert "class:Worker" in labels

    for chunk in chunks:
        expected_slice = "\n".join(lines[chunk["start_line"] - 1 : chunk["end_line"]])
        assert chunk["text"] == expected_slice


def test_chunker_fallback_for_non_python_and_syntax_error() -> None:
    js_code = "\n".join(f"const line{i} = {i};" for i in range(1, 21))
    js_chunks = chunk_code(js_code, language="javascript", max_chars=90)

    assert len(js_chunks) > 1
    assert js_chunks[0]["start_line"] == 1
    assert js_chunks[-1]["end_line"] == 20

    broken_py = "\n".join(
        ["def bad(:"] + [f"    x_{i} = {i}" for i in range(1, 15)]
    )
    broken_chunks = chunk_code(broken_py, language="python", max_chars=80)

    assert len(broken_chunks) > 1
    assert broken_chunks[0]["start_line"] == 1
    assert broken_chunks[-1]["end_line"] == 15
