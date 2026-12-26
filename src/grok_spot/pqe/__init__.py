"""Post-quantum encryption provider interface for mesh, intercom, and companion sync."""

from grok_spot.pqe.envelope import Envelope, dumps, loads, unwrap, wrap
from grok_spot.pqe.provider import (
    Encapsulation,
    KeyPair,
    PQEError,
    PQENotConfigured,
    PQEProvider,
    UnconfiguredProvider,
    build_provider,
    load_plugin,
    provider_status,
)

__all__ = [
    "Envelope",
    "Encapsulation",
    "KeyPair",
    "PQEError",
    "PQENotConfigured",
    "PQEProvider",
    "UnconfiguredProvider",
    "build_provider",
    "dumps",
    "load_plugin",
    "loads",
    "provider_status",
    "unwrap",
    "wrap",
]
