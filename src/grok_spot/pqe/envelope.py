"""Versioned binary envelope for PQE-wrapped mesh / intercom / companion frames.

The envelope is a container (JSON header + length-prefixed blobs). It does not
encrypt. A ``PQEProvider`` supplies KEM + AEAD; this module only packs bytes.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

from grok_spot.pqe.provider import Encapsulation, PQEError, PQEProvider

MAGIC = b"GROK-PQE/1\n"
HEADER_MAX = 2048


@dataclass
class Envelope:
    kem: str
    aead: str
    encapsulated_key: bytes
    nonce_and_ct: bytes
    aad: bytes = b""
    post_quantum: bool = False
    provider: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "v": 1,
            "kem": self.kem,
            "aead": self.aead,
            "pq": self.post_quantum,
            "provider": self.provider,
            "ek_len": len(self.encapsulated_key),
            "ct_len": len(self.nonce_and_ct),
            "aad_len": len(self.aad),
        }


def dumps(envelope: Envelope) -> bytes:
    header = json.dumps(envelope.as_dict(), separators=(",", ":")).encode("utf-8")
    if len(header) > HEADER_MAX:
        raise PQEError("PQE envelope header too large")
    return (
        MAGIC
        + struct.pack(">H", len(header))
        + header
        + envelope.encapsulated_key
        + envelope.nonce_and_ct
        + envelope.aad
    )


def loads(blob: bytes) -> Envelope:
    if not blob.startswith(MAGIC):
        raise PQEError("not a GROK-PQE/1 envelope")
    rest = blob[len(MAGIC) :]
    if len(rest) < 2:
        raise PQEError("truncated PQE envelope")
    (header_len,) = struct.unpack(">H", rest[:2])
    rest = rest[2:]
    if header_len > HEADER_MAX or len(rest) < header_len:
        raise PQEError("truncated PQE envelope header")
    try:
        header = json.loads(rest[:header_len].decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise PQEError("invalid PQE envelope header") from exc
    rest = rest[header_len:]
    ek_len = int(header.get("ek_len") or 0)
    ct_len = int(header.get("ct_len") or 0)
    aad_len = int(header.get("aad_len") or 0)
    need = ek_len + ct_len + aad_len
    if len(rest) < need:
        raise PQEError("truncated PQE envelope body")
    ek = rest[:ek_len]
    ct = rest[ek_len : ek_len + ct_len]
    aad = rest[ek_len + ct_len : ek_len + ct_len + aad_len]
    return Envelope(
        kem=str(header.get("kem") or ""),
        aead=str(header.get("aead") or ""),
        encapsulated_key=ek,
        nonce_and_ct=ct,
        aad=aad,
        post_quantum=bool(header.get("pq")),
        provider=str(header.get("provider") or ""),
    )


def wrap(provider: PQEProvider, recipient_public_key: bytes, plaintext: bytes, *, aad: bytes = b"") -> bytes:
    enc: Encapsulation = provider.encapsulate(recipient_public_key)
    sealed = provider.seal(enc.shared_secret, plaintext, aad=aad)
    envelope = Envelope(
        kem=str(provider.kem_algorithm),
        aead=str(provider.aead_algorithm),
        encapsulated_key=enc.ciphertext,
        nonce_and_ct=sealed,
        aad=aad,
        post_quantum=bool(provider.post_quantum),
        provider=str(provider.name),
    )
    return dumps(envelope)


def unwrap(provider: PQEProvider, secret_key: bytes, blob: bytes) -> bytes:
    envelope = loads(blob)
    shared = provider.decapsulate(secret_key, envelope.encapsulated_key)
    return provider.open(shared, envelope.nonce_and_ct, aad=envelope.aad)
