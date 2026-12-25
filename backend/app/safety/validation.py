"""Input validation for incident descriptions and TXT logs.

Rules (simple, strict, and explained to the user in every error message):
- Descriptions: 10–2000 characters after cleaning.
- Logs: .txt only, UTF-8 text, at most 256 KB and 2000 lines; very long lines are truncated.
- Binary files, NUL bytes, UTF-16 files and invalid UTF-8 are rejected.
- Invisible characters (zero-width, bidi overrides), terminal colour codes and other
  control characters are removed, because they can hide text from a human reviewer
  while still being read by an LLM.

HTTP status codes: 413 = too large, 415 = unsupported file type, 422 = invalid content.
"""

import re
import unicodedata
from pathlib import PurePath

from fastapi import HTTPException, UploadFile, status

MIN_DESCRIPTION_CHARS = 10
MAX_DESCRIPTION_CHARS = 2000
MAX_LOG_BYTES = 256 * 1024
MAX_LOG_LINES = 2000
MAX_LINE_CHARS = 1000
TRUNCATION_MARKER = " …[line truncated]"

ALLOWED_EXTENSIONS = {".txt"}
# Browsers usually send text/plain for .txt; some send octet-stream or nothing.
# The real protection is the content check below, not this header (clients can fake it).
ALLOWED_CONTENT_TYPES = {"text/plain", "application/octet-stream", ""}

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # keeps \t (09) and \n (0a)
_MANY_BLANK_LINES = re.compile(r"\n{3,}")


def _reject(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def clean_text(text: str) -> str:
    """Normalise newlines and Unicode; remove ANSI codes, invisible and control characters."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ANSI_ESCAPE.sub("", text)
    text = _INVISIBLE.sub("", text)
    return _CONTROL.sub("", text)


# ---------- Descriptions ----------


def validate_description(raw: str) -> str:
    if len(raw) > MAX_DESCRIPTION_CHARS * 2:  # cheap early exit before any processing
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Description must be at most {MAX_DESCRIPTION_CHARS} characters.")
    text = _MANY_BLANK_LINES.sub("\n\n", clean_text(raw)).strip()
    if len(text) < MIN_DESCRIPTION_CHARS:
        raise _reject(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Please describe the incident in at least {MIN_DESCRIPTION_CHARS} characters.",
        )
    if len(text) > MAX_DESCRIPTION_CHARS:
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Description must be at most {MAX_DESCRIPTION_CHARS} characters.")
    return text


# ---------- Log files ----------


def validate_upload_metadata(filename: str | None, content_type: str | None) -> None:
    extension = PurePath(filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise _reject(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only .txt log files are accepted.")
    base_type = (content_type or "").split(";")[0].strip().lower()
    if base_type not in ALLOWED_CONTENT_TYPES:
        raise _reject(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only plain-text log files are accepted.")


async def read_upload(upload: UploadFile) -> bytes:
    """Read at most MAX_LOG_BYTES + 1 bytes, so a huge upload is never fully loaded into memory."""
    validate_upload_metadata(upload.filename, upload.content_type)
    data = await upload.read(MAX_LOG_BYTES + 1)
    if len(data) > MAX_LOG_BYTES:
        raise _reject(status.HTTP_413_CONTENT_TOO_LARGE, f"Log file must be at most {MAX_LOG_BYTES // 1024} KB.")
    return data


def decode_log_bytes(data: bytes) -> str:
    """Turn uploaded bytes into text, rejecting anything that is not clean UTF-8 text."""
    if len(data) > MAX_LOG_BYTES:
        raise _reject(status.HTTP_413_CONTENT_TOO_LARGE, f"Log file must be at most {MAX_LOG_BYTES // 1024} KB.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, "This file is UTF-16 encoded. Please save it as UTF-8 text.")
    if b"\x00" in data:
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, "This looks like a binary file, not a text log.")
    try:
        text = data.decode("utf-8-sig")  # -sig also strips a UTF-8 byte-order mark
    except UnicodeDecodeError:
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, "Log file must be valid UTF-8 text.") from None
    # Real logs have almost no control characters (ANSI colour codes excluded).
    controls = len(_CONTROL.findall(_ANSI_ESCAPE.sub("", text).replace("\r", "")))
    if text and controls / len(text) > 0.01:
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, "This looks like a binary file, not a text log.")
    return text


def validate_log_text(text: str) -> list[str]:
    """Clean log text and return its lines (line limits enforced, long lines truncated)."""
    if len(text.encode("utf-8")) > MAX_LOG_BYTES:
        raise _reject(status.HTTP_413_CONTENT_TOO_LARGE, f"Logs must be at most {MAX_LOG_BYTES // 1024} KB.")
    lines = clean_text(text).split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if not any(line.strip() for line in lines):
        raise _reject(status.HTTP_422_UNPROCESSABLE_CONTENT, "The log file is empty.")
    if len(lines) > MAX_LOG_LINES:
        raise _reject(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Logs must have at most {MAX_LOG_LINES} lines. Please upload the relevant time window only.",
        )
    return [
        line if len(line) <= MAX_LINE_CHARS else line[:MAX_LINE_CHARS] + TRUNCATION_MARKER
        for line in lines
    ]
