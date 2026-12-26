"""Password hashing and signed session tokens.

Passwords: Argon2id (winner of the Password Hashing Competition, recommended by OWASP).
    We store only the hash. Verifying re-hashes the attempt and compares.

Session tokens: itsdangerous signs a small JSON payload with SECRET_KEY + a timestamp.
    Anyone can read the payload, but nobody can change it or forge a new one without
    the secret, and tokens older than max_age are rejected.
"""

import threading
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.core.config import get_settings

# Argon2id with OWASP's recommended minimum configuration (Password Storage Cheat Sheet:
# 19 MiB memory, 2 iterations, 1 lane). The library default uses 64 MiB per hash, which does not
# leave room next to an investigation on a 512 MB host. Hashes made with other parameters still
# verify and are upgraded at the next login (password_needs_rehash).
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

# Cap simultaneous hashes as well, so a burst of logins queues (latency) instead of adding
# memory without limit: 2 x ~19 MiB at most.
_hash_slots = threading.BoundedSemaphore(max(1, get_settings().max_concurrent_password_hashes))

# Used when an email does not exist, so a failed login takes the same time either way.
# Otherwise attackers could discover registered emails by timing the response.
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

# Separate "salts" make a user token unusable as a guest token and vice versa.
USER_SESSION_SALT = "opspilot.user-session"
GUEST_SESSION_SALT = "opspilot.guest-session"


# ---------- Passwords ----------


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        with _hash_slots:
            ok = _hasher.verify(password_hash or _DUMMY_HASH, password)
        return ok and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """True if the hash used older/weaker parameters; we upgrade it on next login."""
    return _hasher.check_needs_rehash(password_hash)


# ---------- Signed tokens ----------


def _serializer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key.get_secret_value(), salt=salt)


def create_token(payload: dict[str, Any], salt: str) -> str:
    return _serializer(salt).dumps(payload)


def read_token(token: str | None, salt: str, max_age_seconds: int) -> dict[str, Any] | None:
    """Return the payload if the signature is valid and not expired, otherwise None."""
    if not token:
        return None
    try:
        payload = _serializer(salt).loads(token, max_age=max_age_seconds)
    except BadSignature:  # also covers SignatureExpired
        return None
    return payload if isinstance(payload, dict) else None
