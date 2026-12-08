from pathlib import Path


def read_nonempty_lines(file_path: Path) -> list[str]:
    """Read stripped non-empty lines from a UTF-8 text file."""
    with file_path.open("r", encoding="utf-8") as handle:
        return [line.strip() for line in handle if line.strip()]
