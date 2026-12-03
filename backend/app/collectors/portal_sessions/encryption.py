"""Encryption and key management for portal session"""

import json

import keyring
from cryptography.fernet import Fernet, InvalidToken
from keyring.backends.macOS import Keyring as MacOSKeyring

from app.collectors.portal_sessions.models import (
    SessionEncryptionError,
)


class SessionKeyManager:
    """Manages encryption keys using macOS Keychain"""

    def __init__(self, service_name: str):
        self.service_name = service_name
        self.backend = keyring.get_keyring()

        if not isinstance(self.backend, MacOSKeyring):
            raise SessionEncryptionError(
                "A supported secure Keychain backend is required"
            )

    def get_key(
            self,
            version: int = 1,
            *,
            create: bool = False,
    ) -> bytes:
        if version < 1:
            raise SessionEncryptionError(
                "Invalid encryption key version"
            )

        account = f"portal-session-key-v{version}"

        try:
            existing = self.backend.get_password(
                self.service_name,
                account,
            )

            if existing:
                key = existing.encode("ascii")
                Fernet(key)
                return key

            if not create:
                raise SessionEncryptionError(
                    "Session encryption key is unavailable"
                )

            key = Fernet.generate_key()

            self.backend.set_password(
                self.service_name,
                account,
                key.decode("ascii"),
            )

            return key

        except SessionEncryptionError:
            raise

        except Exception:
            raise SessionEncryptionError(
                "unable to access session encryption key"
            ) from None

class SessionCipher:
    """Encrypts and decrypts session payloads"""

    def __init__(self, key: bytes):
        try:
            self.cipher = Fernet(key)

        except (ValueError, TypeError):
            raise SessionEncryptionError(
                "Invalid session encryption key"
            ) from None

    def encrypt(self, payload: dict) -> bytes:
        try:
            serialized = json.dumps(
                payload,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")

            return self.cipher.encrypt(serialized)

        except (TypeError, ValueError):
            raise SessionEncryptionError(
                "Unable to serialize session payload"
            ) from None

    def decrypt(self, encrypted: bytes) -> dict:
        try:
            decrypted = self.cipher.decrypt(encrypted)

            payload = json.loads(
                decrypted.decode("utf-8")
            )

            if not isinstance(payload, dict):
                raise ValueError("Invalid payload")

            return payload

        except (
            InvalidToken,
            UnicodeDecodeError,
            ValueError,
            TypeError,
        ):
            raise SessionEncryptionError(
                "Unable to decrypt session payload"
            ) from None