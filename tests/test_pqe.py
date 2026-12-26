import pytest

from grok_spot.pqe import (
    Envelope,
    Encapsulation,
    KeyPair,
    PQENotConfigured,
    UnconfiguredProvider,
    build_provider,
    dumps,
    loads,
    provider_status,
    unwrap,
    wrap,
)
from grok_spot.pqe.provider import PQEError


class LoopbackProvider:
    """Test double for the envelope/plugin contract. Not a cipher."""

    name = "test-loopback"
    kem_algorithm = "X25519"
    aead_algorithm = "AES-256-GCM"
    post_quantum = False

    def available(self) -> bool:
        return True

    def generate_keypair(self) -> KeyPair:
        return KeyPair(public_key=b"pub", secret_key=b"sec", algorithm=self.kem_algorithm)

    def encapsulate(self, public_key: bytes) -> Encapsulation:
        return Encapsulation(ciphertext=public_key + b"-ek", shared_secret=b"k" * 32)

    def decapsulate(self, secret_key: bytes, ciphertext: bytes) -> bytes:
        return b"k" * 32

    def seal(self, key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
        return b"n" * 12 + plaintext

    def open(self, key: bytes, ciphertext: bytes, aad: bytes = b"") -> bytes:
        return ciphertext[12:]


def test_unconfigured_refuses_to_invent_a_cipher() -> None:
    provider = build_provider({})
    assert isinstance(provider, UnconfiguredProvider)
    assert provider.available() is False
    assert provider.post_quantum is False
    with pytest.raises(PQENotConfigured):
        provider.seal(b"x", b"hello")
    status = provider_status(provider)
    assert status["configured"] is False
    assert "plugin" in (status["reason"] or "").lower() or "PQE" in (status["reason"] or "")


def test_envelope_roundtrip_without_claiming_crypto() -> None:
    env = Envelope(
        kem="ML-KEM-768",
        aead="AES-256-GCM",
        encapsulated_key=b"ek-bytes",
        nonce_and_ct=b"ct-bytes",
        aad=b"grok-spot/intercom",
        post_quantum=True,
        provider="noic-pending",
    )
    blob = dumps(env)
    assert blob.startswith(b"GROK-PQE/1\n")
    back = loads(blob)
    assert back.kem == "ML-KEM-768"
    assert back.encapsulated_key == b"ek-bytes"
    assert back.aad == b"grok-spot/intercom"


def test_plugin_wrap_unwrap_uses_provider_contract() -> None:
    provider = LoopbackProvider()
    keys = provider.generate_keypair()
    blob = wrap(provider, keys.public_key, b"drop-in-pcm", aad=b"grok-spot/intercom")
    plain = unwrap(provider, keys.secret_key, blob)
    assert plain == b"drop-in-pcm"


def test_unknown_backend_rejected() -> None:
    with pytest.raises(PQEError):
        build_provider({"backend": "homemade-xor"})


def test_classical_provider_if_cryptography_installed() -> None:
    try:
        provider = build_provider({"backend": "classical"})
    except PQEError:
        pytest.skip("cryptography extra not installed")
    if not provider.available():
        pytest.skip("cryptography extra not installed")
    assert provider.post_quantum is False
    assert provider.kem_algorithm == "X25519"
    assert provider.aead_algorithm == "AES-256-GCM"
    keys = provider.generate_keypair()
    blob = wrap(provider, keys.public_key, b"hello-pqe", aad=b"aad")
    assert unwrap(provider, keys.secret_key, blob) == b"hello-pqe"
