"""Ed25519 key management abstraction (private keys never stored in DB or source control)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


class KeyManagementError(Exception):
    """Typed domain error for signing key configuration or lookup failures."""

    def __init__(self, message: str, *, status_code: int, code: str = "KEY_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True, slots=True)
class PublicKeyMetadata:
    """Non-sensitive Ed25519 public-key metadata safe for persistence and API exposure."""

    key_id: str
    algorithm: str
    public_key_pem: str
    key_status: str


class KeyManagementProvider(Protocol):
    """Abstraction boundary for local dev env keys vs. production KMS/HSM."""

    def get_active_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        """Return (key_id, Ed25519PrivateKey) for signing new authorization tokens."""
        ...

    def get_public_key(self, key_id: str) -> Ed25519PublicKey | None:
        """Resolve a trusted Ed25519PublicKey by key_id for signature verification."""
        ...

    def list_public_keys(self) -> list[PublicKeyMetadata]:
        """Return non-sensitive public key metadata."""
        ...


def public_key_to_pem(public_key: Ed25519PublicKey) -> str:
    """Serialize an Ed25519 public key to UTF-8 PEM."""
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")


def load_private_key_from_pem(pem_text: str) -> Ed25519PrivateKey:
    """Load an Ed25519PrivateKey from PEM text."""
    # Support '\n'-escaped env var strings safely.
    normalized = pem_text.replace("\\n", "\n").encode("utf-8")
    loaded = serialization.load_pem_private_key(normalized, password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise KeyManagementError(
            "Configured signing key is not an Ed25519 private key.",
            status_code=500,
            code="INVALID_KEY_ALGORITHM",
        )
    return loaded


def load_public_key_from_pem(pem_text: str) -> Ed25519PublicKey:
    """Load an Ed25519PublicKey from PEM text."""
    normalized = pem_text.replace("\\n", "\n").encode("utf-8")
    loaded = serialization.load_pem_public_key(normalized)
    if not isinstance(loaded, Ed25519PublicKey):
        raise KeyManagementError(
            "Configured trusted public key is not an Ed25519 public key.",
            status_code=500,
            code="INVALID_KEY_ALGORITHM",
        )
    return loaded


class UnconfiguredEd25519KeyProvider:
    """Fail-closed provider when no Ed25519 signing key is configured."""

    def get_active_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        raise KeyManagementError(
            "No Ed25519 signing key is configured (set S5_ED25519_PRIVATE_KEY_PEM).",
            status_code=503,
            code="KEY_PROVIDER_NOT_CONFIGURED",
        )

    def get_public_key(self, key_id: str) -> Ed25519PublicKey | None:
        return None

    def list_public_keys(self) -> list[PublicKeyMetadata]:
        return []


class EnvEd25519KeyProvider:
    """Environment-configured Ed25519 provider for local/dev and KMS-free testing."""

    def __init__(
        self,
        *,
        active_key_id: str,
        private_key_pem: str,
        trusted_public_keys_json: str | None = None,
    ) -> None:
        self._active_key_id = active_key_id.strip()
        self._private_key = load_private_key_from_pem(private_key_pem)
        self._public_keys: dict[str, tuple[Ed25519PublicKey, str]] = {
            self._active_key_id: (self._private_key.public_key(), "ACTIVE")
        }
        if trusted_public_keys_json:
            raw_map = json.loads(trusted_public_keys_json)
            if isinstance(raw_map, dict):
                for kid, pem in raw_map.items():
                    if (
                        isinstance(kid, str)
                        and isinstance(pem, str)
                        and kid not in self._public_keys
                    ):
                        self._public_keys[kid] = (load_public_key_from_pem(pem), "ROTATED")

    def get_active_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        return self._active_key_id, self._private_key

    def get_public_key(self, key_id: str) -> Ed25519PublicKey | None:
        entry = self._public_keys.get(key_id)
        return entry[0] if entry is not None else None

    def list_public_keys(self) -> list[PublicKeyMetadata]:
        return [
            PublicKeyMetadata(
                key_id=kid,
                algorithm="Ed25519",
                public_key_pem=public_key_to_pem(pub),
                key_status=status,
            )
            for kid, (pub, status) in self._public_keys.items()
        ]


class InMemoryEd25519KeyProvider:
    """In-memory Ed25519 provider supporting key rotation & revocation for deterministic tests."""

    def __init__(self, *, active_key_id: str = "test-ed25519-k1") -> None:
        priv = Ed25519PrivateKey.generate()
        self._active_key_id = active_key_id
        self._private_keys: dict[str, Ed25519PrivateKey] = {active_key_id: priv}
        self._public_keys: dict[str, tuple[Ed25519PublicKey, str]] = {
            active_key_id: (priv.public_key(), "ACTIVE")
        }

    def rotate_key(self, new_key_id: str) -> str:
        """Rotate to a new Ed25519 key while retaining previous public key as ROTATED."""
        old_pub, _ = self._public_keys[self._active_key_id]
        self._public_keys[self._active_key_id] = (old_pub, "ROTATED")

        new_priv = Ed25519PrivateKey.generate()
        self._active_key_id = new_key_id
        self._private_keys[new_key_id] = new_priv
        self._public_keys[new_key_id] = (new_priv.public_key(), "ACTIVE")
        return new_key_id

    def revoke_key(self, key_id: str) -> None:
        if key_id in self._public_keys:
            pub, _ = self._public_keys[key_id]
            self._public_keys[key_id] = (pub, "REVOKED")

    def get_active_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        return self._active_key_id, self._private_keys[self._active_key_id]

    def get_public_key(self, key_id: str) -> Ed25519PublicKey | None:
        entry = self._public_keys.get(key_id)
        if entry is None or entry[1] == "REVOKED":
            return None
        return entry[0]

    def list_public_keys(self) -> list[PublicKeyMetadata]:
        return [
            PublicKeyMetadata(
                key_id=kid,
                algorithm="Ed25519",
                public_key_pem=public_key_to_pem(pub),
                key_status=status,
            )
            for kid, (pub, status) in self._public_keys.items()
        ]
