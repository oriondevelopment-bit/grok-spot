"""Sanitized config bundle export / import for cloning settings across Spots.

Never includes API keys, tokens, Wi-Fi passwords, or other secrets.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from grok_spot.spot_settings import SECRET_KEYS, _strip_secrets, merge_updates

BUNDLE_VERSION = 1


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def export_bundle(
    raw_config: dict[str, Any] | None,
    *,
    memory_markdown: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cleaned = _strip_secrets(raw_config or {})
    # Belt and suspenders: drop env-style keys if they snuck into YAML.
    cleaned = _strip_secrets(cleaned)
    bundle = {
        "grok_spot_bundle": BUNDLE_VERSION,
        "exported_at": utcnow(),
        "config": cleaned,
        "memory_markdown": memory_markdown or "",
    }
    if extra:
        for key, value in extra.items():
            if str(key).lower() not in SECRET_KEYS:
                bundle[key] = value
    _assert_no_secrets(bundle)
    return bundle


def _walk_keys(obj: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            keys.append(str(key))
            keys.extend(_walk_keys(value))
    elif isinstance(obj, list):
        for item in obj:
            keys.extend(_walk_keys(item))
    return keys


def _assert_no_secrets(payload: Any) -> None:
    for key in _walk_keys(payload):
        if key.lower() in SECRET_KEYS:
            raise ValueError(f"refusing to export secret key {key}")


def import_bundle(current: dict[str, Any] | None, bundle: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(bundle, dict) or int(bundle.get("grok_spot_bundle") or 0) < 1:
        raise ValueError("not a grok-spot settings bundle")
    incoming = bundle.get("config")
    if not isinstance(incoming, dict):
        raise ValueError("bundle.config must be a mapping")
    cleaned = _strip_secrets(incoming)
    merged = merge_updates(current or {}, cleaned)
    return _strip_secrets(merged)


def contains_secrets(payload: Any) -> bool:
    return any(key.lower() in SECRET_KEYS for key in _walk_keys(payload))
