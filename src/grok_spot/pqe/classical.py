"""Optional classical (not post-quantum) X25519 + AES-256-GCM provider.

Uses the ``cryptography`` library only — standard algorithms, no homemade
construction beyond HKDF-SHA256 as specified in RFC 5869 / NIST SP 800-56C.
Labeled ``post_quantum=False`` so it cannot be mistaken for NOIC PQE.
"""

from __future__ import annotations

import os

from grok_spot.pqe.provider import Encapsulation, KeyPair, PQEError


class ClassicalX25519AesGcm:
    name = "classical-x25519-aesgcm"
    kem_algorithm = "X25519"
    aead_algorithm = "AES-256-GCM"
    post_quantum = False

    def available(self) -> bool:
        try:
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: F401
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        except ImportError:
            return False
        return True

    def _require(self) -> None:
        if not self.available():
            raise PQEError("Install cryptography for classical X25519+AES-GCM, or set pqe.plugin for real PQE.")

    def generate_keypair(self) -> KeyPair:
        self._require()
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

        private = X25519PrivateKey.generate()
        return KeyPair(
            public_key=private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
            secret_key=private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()),
            algorithm=self.kem_algorithm,
        )

    def encapsulate(self, public_key: bytes) -> Encapsulation:
        self._require()
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        eph = X25519PrivateKey.generate()
        peer = X25519PublicKey.from_public_bytes(public_key)
        shared = eph.exchange(peer)
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"grok-spot/classical/x25519").derive(shared)
        ct = eph.public_key().public_bytes(
            __import__("cryptography.hazmat.primitives.serialization", fromlist=["Encoding"]).Encoding.Raw,
            __import__("cryptography.hazmat.primitives.serialization", fromlist=["PublicFormat"]).PublicFormat.Raw,
        )
        return Encapsulation(ciphertext=ct, shared_secret=key)

    def decapsulate(self, secret_key: bytes, ciphertext: bytes) -> bytes:
        self._require()
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        private = X25519PrivateKey.from_private_bytes(secret_key)
        peer = X25519PublicKey.from_public_bytes(ciphertext)
        shared = private.exchange(peer)
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"grok-spot/classical/x25519").derive(shared)

    def seal(self, key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
        self._require()
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = os.urandom(12)
        return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)

    def open(self, key: bytes, ciphertext: bytes, aad: bytes = b"") -> bytes:
        self._require()
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(ciphertext) < 13:
            raise PQEError("AES-GCM ciphertext too short")
        nonce, body = ciphertext[:12], ciphertext[12:]
        return AESGCM(key).decrypt(nonce, body, aad)
