"""Symmetric encryption helper for target DB credentials."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class CredentialCipher:
    """Encrypts and decrypts database passwords using Fernet (AES-128-CBC + HMAC-SHA256)."""

    def __init__(self, secret_key: str) -> None:
        if not secret_key or len(secret_key) < 12:
            raise ValueError("Encryption secret key must be at least 12 characters long")
        digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
        fernet_key = base64.urlsafe_b64encode(digest)
        self._fernet = Fernet(fernet_key)

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Failed to decrypt stored credential token") from exc
