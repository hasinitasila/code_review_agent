import io
import stat
import struct
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.files.zip_extract import ZipValidationError, extract_zip
from app.main import app


def _make_zip(
    entries: list[tuple[str, bytes, int | None]],
    *,
    compression: int = zipfile.ZIP_STORED,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=compression) as zf:
        for name, data, ext_attr in entries:
            info = zipfile.ZipInfo(name)
            info.compress_type = compression
            if ext_attr is not None:
                info.external_attr = ext_attr
            zf.writestr(info, data)
    return buf.getvalue()


def test_extract_zip_valid_and_skips_unsafe_entries(tmp_path: Path) -> None:
    symlink_attr = (0o120777 << 16)
    nested_zip = _make_zip([("inner.py", b"x = 1\n", None)])

    raw_initial = _make_zip(
        [
            ("./src/app.py", b"def ok():\n    return 1\n", None),
            ("src/patch.diff", b"--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x=1\n+x=2\n", None),
            ("../escape.py", b"x = 1\n", None),
            ("/abs/evil.py", b"x = 1\n", None),
            ("C:/win.py", b"x = 1\n", None),
            ("a/../../x.py", b"x = 1\n", None),
            ("link.py", b"/etc/passwd", symlink_attr),
            ("dir/", b"", None),
            ("node_modules/pkg/index.js", b"const a = 1;\n", None),
            ("vendor/bundle.min.js", b"var a=1;", None),
            ("nested.zip", nested_zip, None),
            ("bin.py", b"abc\x00def", None),
            ("bad_utf8.py", b"\xff\xfe\xfd", None),
            ("readme.md", b"# hello", None),
        ]
    )
    # Patch local and central headers so both contain literal backslash "C:\win.py" (same byte length)
    raw = raw_initial.replace(b"C:/win.py", b"C:\\win.py")

    # Verify zipfile preserved exact unsafe names, symlink external_attr, and nested archive
    with zipfile.ZipFile(io.BytesIO(raw), mode="r") as zf_check:
        info_by_name = {i.filename: i for i in zf_check.infolist()}
        for expected_name in (
            "./src/app.py",
            "../escape.py",
            "/abs/evil.py",
            "a/../../x.py",
            "nested.zip",
        ):
            assert expected_name in info_by_name
        assert "C:\\win.py" in info_by_name or "C:/win.py" in info_by_name
        assert info_by_name["link.py"].external_attr == symlink_attr
        assert stat.S_ISLNK((info_by_name["link.py"].external_attr >> 16) & 0o170000)

    files, skipped, totals = extract_zip(raw, max_files_per_batch=10, max_code_chars=20000)
    assert [f["path"] for f in files] == ["src/app.py", "src/patch.diff"]
    assert files[0]["language"] == "python"
    assert files[0]["mode"] == "code"
    assert files[1]["mode"] == "diff"
    assert totals["accepted"] == 2
    assert len(skipped) == 12
    assert any(
        s["path"] == "C:/win.py"
        and ("drive" in s["reason"].lower() or "backslash" in s["reason"].lower())
        for s in skipped
    )
    assert list(tmp_path.iterdir()) == []


def test_extract_zip_rejects_bad_archives_and_compression_bomb() -> None:
    with pytest.raises(ZipValidationError):
        extract_zip(b"")
    with pytest.raises(ZipValidationError):
        extract_zip(b"not a zip")
    with pytest.raises(ZipValidationError):
        extract_zip(_make_zip([("a.py", b"x = 1\n", None)]), max_zip_bytes=10)

    # Too many entries
    many = _make_zip([(f"f{i}.py", b"x=1\n", None) for i in range(6)])
    with pytest.raises(ZipValidationError):
        extract_zip(many, max_zip_entries=5)

    # Encrypted flag_bits: zipfile.writestr() resets flag_bits to 0, so patch raw headers
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w") as zf:
        zf.writestr("secret.py", b"x=1")
    enc_raw = bytearray(buf.getvalue())
    lhf_idx = enc_raw.index(b"PK\x03\x04")
    enc_raw[lhf_idx + 6] |= 0x01
    cdh_idx = enc_raw.index(b"PK\x01\x02")
    enc_raw[cdh_idx + 8] |= 0x01
    enc_bytes = bytes(enc_raw)
    with zipfile.ZipFile(io.BytesIO(enc_bytes), mode="r") as zf_check:
        assert (zf_check.infolist()[0].flag_bits & 1) == 1
    with pytest.raises(ZipValidationError):
        extract_zip(enc_bytes)

    # Highly compressible in-memory bomb -> isolate compression ratio rule
    bomb_data = b"A" * 200_000
    bomb_zip = _make_zip([("bomb.py", bomb_data, None)], compression=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(io.BytesIO(bomb_zip), mode="r") as zf_check:
        bomb_info = zf_check.infolist()[0]
        assert bomb_info.file_size == 200_000
        assert bomb_info.compress_size > 0
        assert (bomb_info.file_size / bomb_info.compress_size) > 100

    # Case 1: explicit ratio=20, size caps raised so only ratio triggers
    files, skipped, _ = extract_zip(
        bomb_zip,
        max_compression_ratio=20,
        max_code_chars=500_000,
        max_uncompressed_total_bytes=5_000_000,
    )
    assert files == []
    assert any(
        s["path"] == "bomb.py"
        and "compression ratio exceeds safety limit" in s["reason"].lower()
        for s in skipped
    )

    # Case 2: default MAX_COMPRESSION_RATIO (100) still catches the 200,000-byte deflate bomb
    files_def, skipped_def, _ = extract_zip(
        bomb_zip,
        max_code_chars=500_000,
        max_uncompressed_total_bytes=5_000_000,
    )
    assert files_def == []
    assert any(
        s["path"] == "bomb.py"
        and "compression ratio exceeds safety limit" in s["reason"].lower()
        for s in skipped_def
    )

    # Case 3: ZIP_STORED entry over max_code_chars (ratio ~1.0) triggers size reason separately
    stored_big = _make_zip([("stored_big.py", bomb_data, None)], compression=zipfile.ZIP_STORED)
    files_size, skipped_size, _ = extract_zip(stored_big, max_code_chars=20000)
    assert files_size == []
    assert any(
        s["path"] == "stored_big.py"
        and "entry exceeds uncompressed size or character limit" in s["reason"].lower()
        for s in skipped_size
    )


def test_extract_zip_lying_file_size_and_file_count_cap() -> None:
    # Variant 1 (ZIP_STORED): lying ZipInfo.file_size (claims 10 bytes in both headers, actually 500 bytes)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("big.py", b"x" * 500)
    raw = bytearray(buf.getvalue())
    lhf_idx = raw.index(b"PK\x03\x04")
    raw[lhf_idx + 22 : lhf_idx + 26] = struct.pack("<I", 10)
    cdh_idx = raw.index(b"PK\x01\x02")
    raw[cdh_idx + 24 : cdh_idx + 28] = struct.pack("<I", 10)
    patched = bytes(raw)
    with zipfile.ZipFile(io.BytesIO(patched), mode="r") as zf_check:
        assert zf_check.infolist()[0].file_size == 10
    files, skipped, _ = extract_zip(patched, max_code_chars=100)
    assert files == []
    assert any(s["path"] == "big.py" and s["reason"] == "Corrupt Zip entry" for s in skipped)

    # Variant 2 (ZIP_DEFLATED): declared size in both headers smaller than real decompressed size
    buf_def = io.BytesIO()
    with zipfile.ZipFile(buf_def, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("big_deflated.py")
        info.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(info, b"y" * 500)
    raw_def = bytearray(buf_def.getvalue())
    lhf_d = raw_def.index(b"PK\x03\x04")
    raw_def[lhf_d + 22 : lhf_d + 26] = struct.pack("<I", 10)
    cdh_d = raw_def.index(b"PK\x01\x02")
    raw_def[cdh_d + 24 : cdh_d + 28] = struct.pack("<I", 10)
    patched_def = bytes(raw_def)
    with zipfile.ZipFile(io.BytesIO(patched_def), mode="r") as zf_check:
        assert zf_check.infolist()[0].file_size == 10
    files_def, skipped_def, _ = extract_zip(patched_def, max_code_chars=100)
    assert files_def == []
    assert any(
        s["path"] == "big_deflated.py" and s["reason"] == "Corrupt Zip entry"
        for s in skipped_def
    )

    # File count cap
    three = _make_zip([(f"f{i}.py", b"x = 1\n", None) for i in range(3)])
    accepted, skipped2, _ = extract_zip(three, max_files_per_batch=2)
    assert len(accepted) == 2
    assert len(skipped2) == 1

    # Endpoint check
    client = TestClient(app)
    res = client.post(
        "/files/extract-zip",
        content=three,
        headers={"Content-Type": "application/zip"},
    )
    assert res.status_code == 200
    assert len(res.json()["files"]) == 3
