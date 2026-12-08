from pathlib import Path

from app.schemas import SampleDetail, SampleSummary

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"

_SAMPLE_CATALOG: list[SampleSummary] = [
    SampleSummary(
        id="buggy_app",
        display_name="Buggy Order App",
        filename="buggy_app.py",
        language="python",
        mode="code",
        description="Python module with deliberate SQL injection, eval, bare except, mutable defaults, and slow loops.",
    ),
    SampleSummary(
        id="sample_diff",
        display_name="Users Diff Patch",
        filename="sample_diff.patch",
        language="python",
        mode="diff",
        description="Unified diff adding hardcoded credentials, SQL injection, eval, and bare except.",
    ),
    SampleSummary(
        id="clean_app",
        display_name="Clean User Service",
        filename="clean_app.py",
        language="python",
        mode="code",
        description="Well-structured Python file with parameterized queries and context managers.",
    ),
    SampleSummary(
        id="buggy_js",
        display_name="Buggy JS Handler",
        filename="buggy_js.js",
        language="javascript",
        mode="code",
        description="JavaScript module with innerHTML XSS, eval, missing await, loose equality, and nested loops.",
    ),
    SampleSummary(
        id="buggy_ts",
        display_name="Buggy TS Service",
        filename="buggy_ts.ts",
        language="typescript",
        mode="code",
        description="TypeScript module with unsafe any, non-null assertion, eval, and innerHTML.",
    ),
    SampleSummary(
        id="sample_diff_bug",
        display_name="Discount Diff Bug",
        filename="sample_diff_bug.patch",
        language="python",
        mode="diff",
        description="Unified diff introducing eval() on user input and a bare except clause.",
    ),
]

_CATALOG_BY_ID: dict[str, SampleSummary] = {
    item.id: item for item in _SAMPLE_CATALOG
}


def list_samples() -> list[SampleSummary]:
    """Return metadata for all available demo samples."""
    return list(_SAMPLE_CATALOG)


def get_sample(sample_id: str) -> SampleDetail:
    """Return a sample's metadata and file content, guarding strictly against path traversal."""
    cleaned = sample_id.strip()
    if (
        not cleaned
        or ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or "\x00" in cleaned
    ):
        raise ValueError("Invalid sample identifier.")

    meta = _CATALOG_BY_ID.get(cleaned)
    if meta is None:
        raise FileNotFoundError(f"Sample '{cleaned}' was not found.")

    base_dir = SAMPLES_DIR.resolve()
    target_path = (SAMPLES_DIR / meta.filename).resolve()
    if not target_path.is_relative_to(base_dir) or not target_path.is_file():
        raise FileNotFoundError(f"Sample file for '{cleaned}' is unavailable.")

    content = target_path.read_text(encoding="utf-8")
    return SampleDetail(**meta.model_dump(), content=content)
