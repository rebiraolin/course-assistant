"""Password hashing with scrypt, from Python's standard library.

Only the hash is stored. It cannot be turned back into the password, and it is
slow on purpose, so guessing many passwords takes too long.
"""

import base64
import hashlib
import secrets

_SETTINGS = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SETTINGS)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def password_matches(password: str, stored: str) -> bool:
    salt, digest = (base64.b64decode(part) for part in stored.split("$"))
    return secrets.compare_digest(
        hashlib.scrypt(password.encode(), salt=salt, **_SETTINGS), digest
    )
