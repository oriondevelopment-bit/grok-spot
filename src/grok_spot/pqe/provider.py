"""Swappable post-quantum encryption provider contract.

This module does **not** invent a cipher. Production mesh / intercom / companion
sync traffic stays on TLS 1.3 until a real PQE plugin is configured.

NOIC Security's algorithm/library plugs in via ``pqe.plugin`` (Python import
path exposing a ``PQEProvider``). Until then, ``build_provider`` returns
``UnconfiguredProvider``.

Optional extra ``cryptography`` enables a *classical* X25519 + AES-256-GCM
provider, labeled as not post-quantum, for local testing of the envelope.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


class PQEError(RuntimeError):
    """Provider refused or failed a cryptographic operation."""


class PQENotConfigured(PQEError):
    """No PQE plugin is loaded. Do not send sensitive mesh traffic."""


@dataclass(frozen=True)
class KeyPair:
    public_key: bytes
    secret_key: bytes
    algorithm: str


@dataclass(frozen=True)
class Encapsulation:
    ciphertext: bytes
    shared_secret: bytes


@runtime_checkable
class PQEProvider(Protocol):
    """Plug-in contract for NOIC Security (or any FIPS/NIST PQE library).

    Required attributes
    -------------------
    name:
        Stable id, e.g. ``noic-mlkem768``.
    kem_algorithm:
        Standard name only — ``ML-KEM-768`` (FIPS 203), ``ML-KEM-1024``, etc.
        Never a homemade string pretending to be a cipher.
    aead_algorithm:
        Standard AEAD name — ``AES-256-GCM`` or ``ChaCha20-Poly1305``.
    post_quantum:
        True only if the KEM is actually post-quantum.
    """

    name: str
    kem_algorithm: str
    aead_algorithm: str
    post_quantum: bool

    def available(self) -> bool: ...
    def generate_keypair(self) -> KeyPair: ...
    def encapsulate(self, public_key: bytes) -> Encapsulation: ...
    def decapsulate(self, secret_key: bytes, ciphertext: bytes) -> bytes: ...
    def seal(self, key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes: ...
    def open(self, key: bytes, ciphertext: bytes, aad: bytes = b"") -> bytes: ...


class UnconfiguredProvider:
    """Default: honest about missing PQE. Operations raise ``PQENotConfigured``."""

    name = "unconfigured"
    kem_algorithm = ""
    aead_algorithm = ""
    post_quantum = False
    reason = (
        "No PQE plugin configured. Set pqe.plugin to NOIC Security's provider "
        "(import path) once the algorithm is confirmed. Do not invent a cipher. "
        "TLS 1.3 still covers HTTP/WebSocket companion traffic."
    )

    def available(self) -> bool:
        return False

    def generate_keypair(self) -> KeyPair:
        raise PQENotConfigured(self.reason)

    def encapsulate(self, public_key: bytes) -> Encapsulation:
        raise PQENotConfigured(self.reason)

    def decapsulate(self, secret_key: bytes, ciphertext: bytes) -> bytes:
        raise PQENotConfigured(self.reason)

    def seal(self, key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
        raise PQENotConfigured(self.reason)

    def open(self, key: bytes, ciphertext: bytes, aad: bytes = b"") -> bytes:
        raise PQENotConfigured(self.reason)


def load_plugin(path: str) -> PQEProvider:
    module_name, _, attr = path.partition(":")
    module = importlib.import_module(module_name)
    target = getattr(module, attr or "Provider")
    provider = target() if callable(target) else target
    _validate_contract(provider)
    return provider


def _validate_contract(provider: Any) -> None:
    required = ("name", "kem_algorithm", "aead_algorithm", "post_quantum")
    missing = [name for name in required if not hasattr(provider, name)]
    if missing:
        raise PQEError(f"PQE plugin missing attributes: {', '.join(missing)}")
    for method in ("available", "generate_keypair", "encapsulate", "decapsulate", "seal", "open"):
        if not callable(getattr(provider, method, None)):
            raise PQEError(f"PQE plugin missing method {method}()")
    kem = str(getattr(provider, "kem_algorithm") or "")
    if getattr(provider, "post_quantum", False) and kem and not _looks_standard_kem(kem):
        raise PQEError(
            f"post_quantum=True requires a standard KEM name (ML-KEM-*, Kyber*, Classic-McEliece-*), not {kem!r}"
        )


def _looks_standard_kem(name: str) -> bool:
    token = name.strip().upper().replace(" ", "-")
    return token.startswith(("ML-KEM", "KYBER", "CLASSIC-MCELIECE", "FRODOKEM", "BIKE", "HQC", "NTRU"))


def build_provider(config: dict[str, Any] | None = None) -> PQEProvider:
    cfg = config or {}
    plugin = cfg.get("plugin")
    if plugin:
        return load_plugin(str(plugin))
    backend = str(cfg.get("backend") or cfg.get("provider") or "unconfigured").lower()
    if backend in {"classical", "x25519", "x25519-aesgcm", "classical-x25519-aesgcm"}:
        from grok_spot.pqe.classical import ClassicalX25519AesGcm

        return ClassicalX25519AesGcm()
    if backend in {"unconfigured", "none", "off", "tls"}:
        return UnconfiguredProvider()
    raise PQEError(
        f"Unknown pqe.backend {backend!r}. Use unconfigured, classical (optional cryptography extra), "
        "or pqe.plugin for NOIC Security's library."
    )


def provider_status(provider: PQEProvider) -> dict[str, Any]:
    return {
        "name": getattr(provider, "name", type(provider).__name__),
        "kem_algorithm": getattr(provider, "kem_algorithm", "") or None,
        "aead_algorithm": getattr(provider, "aead_algorithm", "") or None,
        "post_quantum": bool(getattr(provider, "post_quantum", False)),
        "available": bool(provider.available()),
        "configured": not isinstance(provider, UnconfiguredProvider),
        "reason": getattr(provider, "reason", None),
    }
