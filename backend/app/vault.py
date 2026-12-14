"""Encryption for stored passwords and connector credentials (AES-256-GCM).

The key is derived from SECRET_KEY. If SECRET_KEY changes, saved secrets can no longer be read and
have to be entered again.
"""
import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings


class VaultError(Exception):
    pass


def _aes() -> AESGCM:
    key = hashlib.sha256(("task-desk-vault:" + get_settings().secret_key).encode()).digest()
    return AESGCM(key)


def encrypt(text: str) -> str:
    nonce = os.urandom(12)
    return base64.b64encode(nonce + _aes().encrypt(nonce, text.encode(), None)).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        raw = base64.b64decode(token)
        return _aes().decrypt(raw[:12], raw[12:], None).decode()
    except (InvalidTag, ValueError):
        raise VaultError("This secret can't be decrypted. SECRET_KEY has changed since it was saved. Enter it again.")
