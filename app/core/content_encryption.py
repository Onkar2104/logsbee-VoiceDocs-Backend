"""Versioned AES-256-GCM envelopes for sensitive fallback payloads."""
import base64
import binascii
import json
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class ContentEncryption:
    """Callers supply stable record/field context as authenticated data."""

    def __init__(self, keys: dict[str, bytes], active_key: str):
        if active_key not in keys or any(
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or len(key) != 32
            for name, key in keys.items()
        ):
            raise ValueError("Invalid fallback encryption key configuration")
        self._keys = dict(keys)
        self._active = active_key

    @classmethod
    def from_config(cls, encoded_keys: str, active_key: str):
        try:
            values = json.loads(encoded_keys)
            if not isinstance(values, dict):
                raise ValueError()
            keys = {name: base64.b64decode(value, validate=True)
                    for name, value in values.items()}
            return cls(keys, active_key)
        except (ValueError, TypeError, binascii.Error):
            raise ValueError("Invalid fallback encryption key configuration") from None

    @staticmethod
    def _aad(key_id: str, context: bytes) -> bytes:
        if not isinstance(context, bytes) or not context:
            raise ValueError("Encryption context is required")
        return b"docsbee-fallback:v1:" + key_id.encode("ascii") + b":" + context

    def encrypt(self, plaintext: bytes, *, context: bytes) -> str:
        key_id = self._active
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._keys[key_id]).encrypt(
            nonce, plaintext, self._aad(key_id, context))
        return "v1:" + key_id + ":" + base64.b64encode(nonce + ciphertext).decode("ascii")

    def decrypt(self, envelope: str, *, context: bytes) -> bytes:
        try:
            version, key_id, encoded = envelope.split(":", 2)
            if version != "v1" or key_id not in self._keys:
                raise ValueError()
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) < 28:
                raise ValueError()
        except (ValueError, TypeError, AttributeError, binascii.Error):
            raise ValueError("Invalid fallback encryption envelope") from None
        return AESGCM(self._keys[key_id]).decrypt(
            raw[:12], raw[12:], self._aad(key_id, context))
