"""Best-effort secret redaction before any text is stored or sent to an LLM.

IMPORTANT: regex redaction CANNOT guarantee that every secret is found. Unusual formats,
secrets written in plain prose ("the password is hunter2") or split across lines can be
missed. That is why users are told never to upload confidential data, and redaction is
one layer of defence, not a guarantee.

Design choices:
- Keep debugging context: `password=[REDACTED]` still tells an engineer a password was
  present, and `postgresql://app:[REDACTED_PASSWORD]@orders-db:5432/orders` keeps the
  user, host, port and database name.
- Never remove line breaks, so log line numbers (L1, L2, ...) stay stable for citations.
- Report only HOW MANY secrets of each kind were redacted, never the values.
- Most specific patterns run first (e.g. JWT before the generic key=value rule).
- Every repetition is bounded ({0,6}, {1,40}, ...) and matches start only at word starts,
  so a crafted upload cannot trigger catastrophic regex backtracking (ReDoS). A test
  runs every rule against adversarial inputs at the maximum upload size.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RedactionResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _keep_line_count(placeholder: str) -> Callable[[re.Match[str]], str]:
    """Replacement that preserves the number of newlines inside the match."""
    return lambda m: placeholder + "\n" * m.group(0).count("\n")


_NOT_ALREADY_REDACTED = r"(?!\[REDACTED)"

_RULES: list[tuple[str, re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (
        "private_key",
        # A whole PEM block; if the END line is missing, redact to the end of the text.
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S),
        _keep_line_count("[REDACTED_PRIVATE_KEY]"),
    ),
    (
        "connection_string_password",
        # scheme://user:password@host -> keep scheme, user and host; hide only the password.
        re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.\-]{0,31}://)([^\s:/@]{1,128}):" + _NOT_ALREADY_REDACTED + r"([^\s@/]{1,256})@"),
        r"\1\2:[REDACTED_PASSWORD]@",
    ),
    (
        "jwt",
        # header.payload.signature, where the header is base64url JSON starting with {" -> "eyJ".
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
        "[REDACTED_JWT]",
    ),
    (
        "bearer_token",
        re.compile(r"(?i)\b(bearer)\s+" + _NOT_ALREADY_REDACTED + r"[A-Za-z0-9\-._~+/]{10,}=*"),
        r"\1 [REDACTED_TOKEN]",
    ),
    (
        "basic_auth",
        re.compile(r"(?i)(authorization\s*[:=]\s*basic)\s+[A-Za-z0-9+/]{8,}={0,2}"),
        r"\1 [REDACTED_TOKEN]",
    ),
    (
        "api_key",
        # Well-known provider key formats (Anthropic, OpenAI, Groq, GitHub, Slack, Stripe, AWS, Google).
        re.compile(
            r"\b(?:sk-ant-[A-Za-z0-9_-]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,}"
            r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}"
            r"|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35})"
        ),
        "[REDACTED_API_KEY]",
    ),
    (
        "secret_assignment",
        # key=value / key: value / "key": "value" where the key name suggests a secret.
        # The key must be followed directly by = or :, so names like token_kid or max_tokens are untouched.
        re.compile(
            r"(?i)(?<![A-Za-z0-9_-])(-{0,2}(?:[A-Za-z0-9]{1,40}[_-]){0,6}(?:password|passwd|pwd|secret|api[_-]?key|apikey"
            r"|access[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|client[_-]?secret"
            r"|private[_-]?key|credentials?))"
            r"(\s*[\"']?\s*[:=]\s*[\"']?)" + _NOT_ALREADY_REDACTED + r"([^\s\"',;&}]+)"
        ),
        r"\1\2[REDACTED]",
    ),
]


def redact(text: str) -> RedactionResult:
    counts: dict[str, int] = {}
    for name, pattern, replacement in _RULES:
        text, n = pattern.subn(replacement, text)
        if n:
            counts[name] = n
    return RedactionResult(text=text, counts=counts)
