"""Scrypt password hash helpers for the environment-configured admin account."""

import hashlib
import hmac
import secrets


SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_LENGTH = 32
SCRYPT_MAX_MEMORY = 64 * 1024 * 1024


def hash_admin_password(password):
    if not isinstance(password, str) or not password or len(password) > 1024:
        raise ValueError("Password must contain between 1 and 1,024 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_LENGTH,
        maxmem=SCRYPT_MAX_MEMORY,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_admin_password(password, encoded_hash):
    if not isinstance(password, str) or len(password) > 1024:
        return False
    try:
        algorithm, n_value, r_value, p_value, salt_hex, digest_hex = encoded_hash.split("$")
        n, r, p = int(n_value), int(r_value), int(p_value)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (AttributeError, TypeError, ValueError):
        return False
    if (
        algorithm != "scrypt"
        or n != SCRYPT_N
        or r != SCRYPT_R
        or p != SCRYPT_P
        or len(salt) != 16
        or len(expected) != SCRYPT_LENGTH
    ):
        return False
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
            maxmem=SCRYPT_MAX_MEMORY,
        )
    except UnicodeError:
        return False
    return hmac.compare_digest(actual, expected)


def is_valid_password_hash(encoded_hash):
    try:
        algorithm, n_value, r_value, p_value, salt_hex, digest_hex = encoded_hash.split("$")
        return (
            algorithm == "scrypt"
            and int(n_value) == SCRYPT_N
            and int(r_value) == SCRYPT_R
            and int(p_value) == SCRYPT_P
            and len(bytes.fromhex(salt_hex)) == 16
            and len(bytes.fromhex(digest_hex)) == SCRYPT_LENGTH
        )
    except (AttributeError, TypeError, ValueError):
        return False
