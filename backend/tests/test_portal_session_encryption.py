import pytest
from cryptography.fernet import Fernet

from app.collectors.portal_sessions.encryption import (
    SessionCipher,
)
from app.collectors.portal_sessions.models import (
    SessionEncryptionError,
)


def test_encrypt_and_decrypt():
    cipher = SessionCipher(Fernet.generate_key())

    payload = {
        "cookies": [],
        "origins": [],
    }

    encrypted = cipher.encrypt(payload)

    assert isinstance(encrypted, bytes)
    assert cipher.decrypt(encrypted) == payload

def test_encrypted_payload_hides_plaintext():
    cipher = SessionCipher(Fernet.generate_key())

    encrypted = cipher.encrypt(
        {"token": "test-secret-value"}
    )

    assert b"test-secret-value" not in encrypted

def test_wrong_key_rejected():
    first = SessionCipher(Fernet.generate_key())
    second = SessionCipher(Fernet.generate_key())

    encrypted = first.encrypt({"test": True})

    with pytest.raises(SessionEncryptionError):
        second.decrypt(encrypted)

def test_modified_ciphertext_rejected():
    cipher = SessionCipher(Fernet.generate_key())

    encrypted = cipher.encrypt({"test": True})

    modified = b"invalid" + encrypted

    with pytest.raises(SessionEncryptionError):
        cipher.decrypt(modified)

def test_invalid_key_rejected():
    with pytest.raises(SessionEncryptionError):
        SessionCipher(b"invalid-key")