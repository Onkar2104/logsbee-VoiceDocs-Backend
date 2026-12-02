import base64
import json

import pytest
from cryptography.exceptions import InvalidTag

from app.core.content_encryption import ContentEncryption


def test_roundtrip_and_random_nonce():
    cipher = ContentEncryption({"first": b"a" * 32}, "first")
    for plaintext in (b"", "मराठी legal document".encode(), bytes(range(256))):
        first = cipher.encrypt(plaintext, context=b"document:123:content")
        second = cipher.encrypt(plaintext, context=b"document:123:content")
        assert first != second
        assert cipher.decrypt(first, context=b"document:123:content") == plaintext


def test_tampering_and_context_substitution_rejected():
    cipher = ContentEncryption({"first": b"a" * 32}, "first")
    encrypted = cipher.encrypt(b"confidential", context=b"document:123:content")
    with pytest.raises(InvalidTag):
        cipher.decrypt(encrypted, context=b"document:456:content")
    version, key, encoded = encrypted.split(":")
    raw = bytearray(base64.b64decode(encoded))
    raw[-1] ^= 1
    tampered = ":".join((version, key, base64.b64encode(raw).decode()))
    with pytest.raises(InvalidTag):
        cipher.decrypt(tampered, context=b"document:123:content")


def test_rotation_reads_old_payload_and_writes_new_key():
    old = ContentEncryption({"old": b"a" * 32}, "old")
    envelope = old.encrypt(b"data", context=b"record")
    rotated = ContentEncryption({"old": b"a" * 32, "new": b"b" * 32}, "new")
    assert rotated.decrypt(envelope, context=b"record") == b"data"
    new = rotated.encrypt(b"data", context=b"record")
    assert new.startswith("v1:new:")
    with pytest.raises(ValueError):
        old.decrypt(new, context=b"record")


def test_configuration_and_malformed_envelopes():
    config = json.dumps({"key": base64.b64encode(b"a" * 32).decode()})
    cipher = ContentEncryption.from_config(config, "key")
    assert cipher.decrypt(cipher.encrypt(b"x", context=b"record"), context=b"record") == b"x"
    for invalid in ("", "[]", '{"key":"bad"}'):
        with pytest.raises(ValueError):
            ContentEncryption.from_config(invalid, "key")
    for invalid in ("plaintext", "v2:key:AAAA", "v1:key:AAAA"):
        with pytest.raises(ValueError):
            cipher.decrypt(invalid, context=b"record")
    with pytest.raises(ValueError):
        cipher.encrypt(b"x", context=b"")
