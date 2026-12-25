"""Secret redaction: catches common patterns, keeps debugging context, avoids false positives.

Fake secrets are assembled at runtime (e.g. "gsk" + "_" + ...) so that no complete
secret-looking string is ever stored in the repository or trips secret scanners.
"""

import time

import pytest

from app.fixtures import load_scenario_logs, scenario_ids
from app.safety.redaction import _RULES, redact
from app.safety.validation import MAX_LOG_BYTES

FAKE_GROQ = "gsk" + "_" + "A1b2C3d4" * 4
FAKE_OPENAI = "sk" + "-proj-" + "Zz9Yy8Xx7Ww6" * 3
FAKE_ANTHROPIC = "sk" + "-ant-" + "api03-" + "Q" * 30
FAKE_GITHUB = "ghp" + "_" + "a1B2c3D4e5" * 4
FAKE_AWS = "AKIA" + "IOSFODNN7EXAMPLE"  # AWS's own documentation example key
FAKE_STRIPE = "sk" + "_live_" + "4eC39HqLyjWDarjtT1zdp7dc"
FAKE_GOOGLE = "AIza" + "SyD" + "x" * 32
FAKE_JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0" + "." + "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
FAKE_PASSWORD = "Hunter2" + "-pa55w0rd!"
FAKE_PEM = (
    "-----BEGIN RSA " + "PRIVATE KEY-----\n"
    "MIIEowIBAAKCAQEA7bq0fakefakefakefakefakefakefakefakefakefake\n"
    "Rk9PQkFSZmFrZWZha2VmYWtlZmFrZWZha2VmYWtlZmFrZWZha2VmYWtl\n"
    "-----END RSA " + "PRIVATE KEY-----"
)

ALL_SECRETS = [FAKE_GROQ, FAKE_OPENAI, FAKE_ANTHROPIC, FAKE_GITHUB, FAKE_AWS, FAKE_STRIPE, FAKE_GOOGLE, FAKE_JWT, FAKE_PASSWORD]


@pytest.mark.parametrize(
    ("line", "secret", "kind", "kept"),
    [
        (f"calling llm with key {FAKE_GROQ}", FAKE_GROQ, "api_key", "calling llm with key"),
        (f"OPENAI={FAKE_OPENAI}", FAKE_OPENAI, "api_key", "OPENAI="),
        (f"client init {FAKE_ANTHROPIC} ok", FAKE_ANTHROPIC, "api_key", "client init"),
        (f"git clone https://{FAKE_GITHUB}@github.com/shopkart/app", FAKE_GITHUB, "api_key", "github.com/shopkart/app"),
        (f"aws key {FAKE_AWS} loaded", FAKE_AWS, "api_key", "loaded"),
        (f"stripe charge with {FAKE_STRIPE}", FAKE_STRIPE, "api_key", "stripe charge"),
        (f"maps key={FAKE_GOOGLE}", FAKE_GOOGLE, "api_key", "maps key="),
        (f"Authorization: Bearer {FAKE_JWT}", FAKE_JWT, "jwt", "Authorization: Bearer"),
        (f"token received {FAKE_JWT} from client", FAKE_JWT, "jwt", "from client"),
        ("Authorization: Bearer abcdef1234567890opaque", "abcdef1234567890opaque", "bearer_token", "Authorization: Bearer [REDACTED_TOKEN]"),
        ("authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA==", "basic_auth", "authorization: Basic [REDACTED_TOKEN]"),
        (f"login failed password={FAKE_PASSWORD} user=bob", FAKE_PASSWORD, "secret_assignment", "user=bob"),
        (f'{{"db_password": "{FAKE_PASSWORD}", "port": 5432}}', FAKE_PASSWORD, "secret_assignment", '"port": 5432'),
        (f"api_key: {FAKE_PASSWORD}", FAKE_PASSWORD, "secret_assignment", "api_key: [REDACTED]"),
        (f"CLIENT_SECRET='{FAKE_PASSWORD}'", FAKE_PASSWORD, "secret_assignment", "CLIENT_SECRET='[REDACTED]"),
        (f"access_token={FAKE_PASSWORD}&page=2", FAKE_PASSWORD, "secret_assignment", "&page=2"),
        (f"psql --password={FAKE_PASSWORD} --host=db", FAKE_PASSWORD, "secret_assignment", "psql --password=[REDACTED] --host=db"),
        (f"X-Api-Key: {FAKE_PASSWORD}", FAKE_PASSWORD, "secret_assignment", "X-Api-Key: [REDACTED]"),
        (f"aws_secret_access_key={FAKE_PASSWORD}", FAKE_PASSWORD, "secret_assignment", "aws_secret_access_key=[REDACTED]"),
    ],
)
def test_common_secret_patterns_are_redacted(line, secret, kind, kept):
    result = redact(line)
    assert secret not in result.text
    assert result.counts.get(kind, 0) >= 1
    assert kept in result.text  # useful context survives


def test_connection_string_keeps_user_host_port_and_database():
    line = f"db connect failed postgresql://orders_app:{FAKE_PASSWORD}@orders-db.internal:5432/orders?sslmode=require"
    result = redact(line)
    assert FAKE_PASSWORD not in result.text
    assert "postgresql://orders_app:[REDACTED_PASSWORD]@orders-db.internal:5432/orders?sslmode=require" in result.text
    assert result.counts == {"connection_string_password": 1}


def test_private_key_block_is_redacted_and_line_count_preserved():
    text = f"line one\n{FAKE_PEM}\nline after key"
    result = redact(text)
    assert "MIIEowIBAAKCAQEA" not in result.text
    assert "[REDACTED_PRIVATE_KEY]" in result.text
    assert result.text.count("\n") == text.count("\n")  # citations (L1, L2...) stay correct
    assert result.text.split("\n")[-1] == "line after key"


def test_truncated_private_key_without_end_marker_is_still_redacted():
    result = redact("config dump:\n-----BEGIN OPENSSH " + "PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAA")
    assert "b3BlbnNzaC1rZXktdjEAAAA" not in result.text


def test_every_kind_of_secret_in_one_log_is_removed_and_counted():
    # Token-shaped secrets are recognised by their format alone; a plain password has no
    # recognisable shape, so it needs its key name (password=...) — see the prose limitation test.
    log = "\n".join(f"line {i}: using {s}" for i, s in enumerate(ALL_SECRETS) if s != FAKE_PASSWORD)
    log += f"\nlogin password={FAKE_PASSWORD}\n{FAKE_PEM}"
    result = redact(log)
    for secret in ALL_SECRETS:
        assert secret not in result.text
    assert result.total >= len(ALL_SECRETS)


def test_redacting_twice_changes_nothing():
    once = redact(f"password={FAKE_PASSWORD} Bearer {FAKE_JWT} postgres://u:{FAKE_PASSWORD}@h/db")
    twice = redact(once.text)
    assert twice.text == once.text
    assert twice.counts == {}


# ---------- No false positives: useful debugging info must survive ----------


@pytest.mark.parametrize("scenario_id", scenario_ids())
def test_demo_logs_contain_no_false_positives(scenario_id):
    """Our realistic ShopKart logs have no secrets; redaction must not change a single character."""
    logs = load_scenario_logs(scenario_id)
    result = redact(logs)
    assert result.text == logs
    assert result.counts == {}


@pytest.mark.parametrize(
    "line",
    [
        "token_kid=shopkart-2026-12-b accepted",
        "max_tokens=1024 temperature=0.2",
        "trace=a91f2c07 conn_id=pool-7 timeout=30s",
        "password reset email sent to user cust_48213",
        "https://shopkart.example:8443/api/v1/orders/123",
        "Basic configuration loaded successfully",
        "bypass=true passwordless_login=enabled",
        "Bearer tokens are validated by the gateway",
    ],
)
def test_harmless_lines_are_unchanged(line):
    assert redact(line).text == line


def test_known_limitation_secret_in_plain_prose_is_not_detected():
    """Documented limitation: regex cannot understand meaning. This test records it honestly."""
    line = "the admin password is " + FAKE_PASSWORD
    assert FAKE_PASSWORD in redact(line).text


# ---------- ReDoS protection ----------

ADVERSARIAL_INPUTS = {
    "word_underscore_chain": "a_" * (MAX_LOG_BYTES // 2),
    "word_dash_chain": "a-" * (MAX_LOG_BYTES // 2),
    "long_word": "a" * MAX_LOG_BYTES,
    "dotted_eyJ_chain": ("eyJ" + "a" * 10 + ".") * (MAX_LOG_BYTES // 14),
    "colon_chain": "x:" * (MAX_LOG_BYTES // 2) + "@",
    "scheme_chain": "a://b:" * (MAX_LOG_BYTES // 6),
    "pem_headers": "-----BEGIN PRIVATE KEY-----" * (MAX_LOG_BYTES // 27),
    "bearer_chain": "bearer " * (MAX_LOG_BYTES // 7),
    "key_equals_chain": "password=" * (MAX_LOG_BYTES // 9),
}


@pytest.mark.parametrize("name", ADVERSARIAL_INPUTS)
def test_redaction_is_fast_on_adversarial_max_size_input(name):
    """A crafted 256 KB upload must not freeze the server (catastrophic regex backtracking)."""
    text = ADVERSARIAL_INPUTS[name]
    started = time.perf_counter()
    redact(text)
    assert time.perf_counter() - started < 2.0, f"redaction too slow on {name}"


def test_every_rule_scales_linearly():
    """Doubling the input should roughly double the time (not quadruple it)."""
    for rule_name, pattern, _ in _RULES:
        for make in (lambda n: "a_" * n, lambda n: ("eyJ" + "a" * 10 + ".") * (n // 7), lambda n: "x:" * n):
            small, large = make(20_000), make(40_000)
            t0 = time.perf_counter(); pattern.subn("", small); t_small = time.perf_counter() - t0
            t0 = time.perf_counter(); pattern.subn("", large); t_large = time.perf_counter() - t0
            assert t_large < max(t_small * 3.5, 0.05), f"{rule_name} looks super-linear"
