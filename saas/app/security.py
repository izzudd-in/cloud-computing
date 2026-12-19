"""Password hashing, and tokens signed with SECRET_KEY."""

import hashlib
import hmac
import secrets
import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# OWASP's 19 MiB Argon2id setting. Two hashes at a time keeps a burst of logins from
# using up the memory of a small container host.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
_hash_slots = threading.BoundedSemaphore(2)


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


# Checked when the email is unknown, so both failures take equally long.
_DUMMY_HASH = hash_password(secrets.token_urlsafe())


def verify_password(password_hash: str | None, password: str) -> bool:
    with _hash_slots:
        try:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
        except (VerificationError, InvalidHashError):
            return False
    return password_hash is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sign(secret_key: str, purpose: str, value: str) -> str:
    message = f"{purpose}:{value}".encode()
    return hmac.new(secret_key.encode(), message, hashlib.sha256).hexdigest()


def same(expected: str, given: str) -> bool:
    return hmac.compare_digest(expected.encode(), given.encode("utf-8", "replace"))
