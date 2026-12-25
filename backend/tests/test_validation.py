"""Description and TXT log validation."""

import asyncio
import io

import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.safety.validation import (
    MAX_DESCRIPTION_CHARS,
    MAX_LINE_CHARS,
    MAX_LOG_BYTES,
    MAX_LOG_LINES,
    TRUNCATION_MARKER,
    clean_text,
    decode_log_bytes,
    read_upload,
    validate_description,
    validate_log_text,
    validate_upload_metadata,
)


def rejected(func, *args) -> int:
    with pytest.raises(HTTPException) as error:
        func(*args)
    return error.value.status_code


# ---------- Descriptions ----------


def test_valid_description_is_cleaned():
    text = validate_description("  Checkout\r\nis failing\n\n\n\n\nsince 14:05  ")
    assert text == "Checkout\nis failing\n\nsince 14:05"


@pytest.mark.parametrize("bad", ["", "   ", "too short", "\u200b" * 50])
def test_description_too_short_or_empty(bad):
    assert rejected(validate_description, bad) == 422


def test_description_too_long():
    assert rejected(validate_description, "a" * (MAX_DESCRIPTION_CHARS + 1)) == 422
    assert rejected(validate_description, "a" * (MAX_DESCRIPTION_CHARS * 3)) == 422
    assert len(validate_description("a" * MAX_DESCRIPTION_CHARS)) == MAX_DESCRIPTION_CHARS


def test_invisible_and_control_characters_are_removed():
    hidden = "Checkout slow\u200b\u202eevil\u2066 \x1b[31mred\x1b[0m\x07 end"
    assert clean_text(hidden) == "Checkout slowevil red end"


# ---------- Upload metadata ----------


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [("app.txt", "text/plain"), ("APP.TXT", "text/plain; charset=utf-8"), ("a.txt", "application/octet-stream"), ("a.txt", None)],
)
def test_allowed_upload_metadata(filename, content_type):
    validate_upload_metadata(filename, content_type)


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("app.log", "text/plain"),
        ("app.pdf", "application/pdf"),
        ("logs.txt.exe", "application/octet-stream"),
        ("image.png", "image/png"),
        ("app.txt", "image/png"),
        ("app.txt", "application/x-msdownload"),
        (None, "text/plain"),
        ("noextension", "text/plain"),
    ],
)
def test_unsupported_upload_metadata(filename, content_type):
    assert rejected(validate_upload_metadata, filename, content_type) == 415


def make_upload(data: bytes, filename="app.txt", content_type="text/plain") -> UploadFile:
    return UploadFile(io.BytesIO(data), filename=filename, headers=Headers({"content-type": content_type}))


def test_read_upload_accepts_small_text_file():
    assert asyncio.run(read_upload(make_upload(b"line one\nline two\n"))) == b"line one\nline two\n"


def test_read_upload_rejects_oversized_file_without_reading_it_all():
    upload = make_upload(b"x" * (MAX_LOG_BYTES * 4))
    with pytest.raises(HTTPException) as error:
        asyncio.run(read_upload(upload))
    assert error.value.status_code == 413
    assert upload.file.tell() == MAX_LOG_BYTES + 1  # stopped reading just past the limit


def test_read_upload_rejects_wrong_type_before_reading():
    upload = make_upload(b"%PDF-1.7", filename="report.pdf", content_type="application/pdf")
    with pytest.raises(HTTPException) as error:
        asyncio.run(read_upload(upload))
    assert error.value.status_code == 415
    assert upload.file.tell() == 0


# ---------- Content: encoding and binary detection ----------


def test_utf8_and_utf8_bom_are_accepted():
    assert decode_log_bytes("café ✓ error\n".encode()) == "café ✓ error\n"
    assert decode_log_bytes(b"\xef\xbb\xbfhello log") == "hello log"


@pytest.mark.parametrize(
    "data",
    [
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",  # PNG image (NUL bytes)
        "error line".encode("utf-16"),  # UTF-16 (Windows 'Unicode')
        b"\xff\xd8\xff\xe0 jpeg-ish \xc3\x28",  # invalid UTF-8
        b"ok\x01\x02\x03\x04\x05\x06\x07\x08" * 20,  # mostly control characters
    ],
)
def test_binary_or_badly_encoded_content_is_rejected(data):
    assert rejected(decode_log_bytes, data) == 422


def test_oversized_bytes_rejected():
    assert rejected(decode_log_bytes, b"a" * (MAX_LOG_BYTES + 1)) == 413


def test_ansi_colour_codes_do_not_count_as_binary():
    coloured = ("\x1b[31mERROR\x1b[0m payment failed\n" * 50).encode()
    assert "ERROR" in decode_log_bytes(coloured)


# ---------- Content: lines ----------


def test_log_lines_are_split_and_trailing_blank_lines_dropped():
    assert validate_log_text("first\r\nsecond\n\nfourth\n\n\n") == ["first", "second", "", "fourth"]


def test_empty_log_rejected():
    assert rejected(validate_log_text, "\n\n   \n") == 422


def test_too_many_lines_rejected():
    assert rejected(validate_log_text, "x\n" * (MAX_LOG_LINES + 1)) == 422
    assert len(validate_log_text("x\n" * MAX_LOG_LINES)) == MAX_LOG_LINES


def test_long_lines_are_truncated_not_rejected():
    lines = validate_log_text("a" * (MAX_LINE_CHARS + 500) + "\nshort")
    assert lines[0] == "a" * MAX_LINE_CHARS + TRUNCATION_MARKER
    assert lines[1] == "short"


def test_pasted_text_over_size_limit_rejected():
    assert rejected(validate_log_text, "é" * MAX_LOG_BYTES) == 413  # 2 bytes per char in UTF-8
