"""Optional MQTT bridge for local lights, plugs, and sensors.

Credentials come from the environment (MQTT_USERNAME / MQTT_PASSWORD), never
from git-tracked YAML. paho-mqtt is an optional extra.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from grok_spot.smarthome import SmartDevice

logger = logging.getLogger("grok_spot.mqtt")


class MQTTBridge:
    def __init__(
        self,
        host: str,
        port: int = 1883,
        *,
        username: str | None = None,
        password: str | None = None,
        topic_prefix: str = "grok-spot",
        client: Any | None = None,
    ):
        self.host = host
        self.port = int(port)
        self.username = username or os.environ.get("MQTT_USERNAME") or None
        self.password = password or os.environ.get("MQTT_PASSWORD") or None
        self.topic_prefix = topic_prefix.rstrip("/")
        self._client = client
        self._cache: dict[str, SmartDevice] = {}
        self._connected = False

    def connect(self) -> None:
        if self._client is None:
            try:
                import paho.mqtt.client as mqtt
            except ImportError as exc:
                raise RuntimeError(
                    "paho-mqtt is not installed. pip install 'grok-spot[iot]'"
                ) from exc
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            if self.username:
                client.username_pw_set(self.username, self.password)
            client.on_message = self._on_message
            client.connect(self.host, self.port, keepalive=30)
            client.subscribe(f"{self.topic_prefix}/#")
            client.loop_start()
            self._client = client
        self._connected = True
        logger.info("MQTT connected to %s:%s prefix=%s", self.host, self.port, self.topic_prefix)

    def close(self) -> None:
        client = self._client
        if client is not None and hasattr(client, "loop_stop"):
            try:
                client.loop_stop()
                client.disconnect()
            except Exception:
                pass
        self._connected = False

    def publish(self, topic: str, payload: str, retain: bool = False) -> None:
        if not topic.startswith(self.topic_prefix):
            topic = f"{self.topic_prefix}/{topic.lstrip('/')}"
        if self._client is None:
            raise RuntimeError("MQTT client is not connected")
        self._client.publish(topic, payload, retain=retain)

    def list_cached(self) -> list[SmartDevice]:
        return list(self._cache.values())

    def _on_message(self, _client: Any, _userdata: Any, message: Any) -> None:
        topic = str(getattr(message, "topic", "") or "")
        payload = getattr(message, "payload", b"")
        if isinstance(payload, bytes):
            text = payload.decode("utf-8", errors="replace")
        else:
            text = str(payload)
        device = parse_mqtt_state(topic, text, prefix=self.topic_prefix)
        if device is not None:
            self._cache[device.device_id] = device


def parse_mqtt_state(topic: str, payload: str, *, prefix: str = "grok-spot") -> SmartDevice | None:
    """Map grok-spot/<kind>/<id>/state JSON-or-plain payloads to a SmartDevice."""
    parts = [p for p in topic.strip("/").split("/") if p]
    if parts and parts[0] == prefix:
        parts = parts[1:]
    if len(parts) < 2:
        return None
    kind, name, *rest = parts
    if rest and rest[-1] in {"set", "cmd", "command"}:
        return None
    kind = kind.rstrip("s")
    if kind == "switch":
        kind = "plug"
    if kind not in {"light", "plug", "thermostat", "lock", "sensor"}:
        return None
    state: str | None = payload
    attrs: dict[str, Any] = {}
    stripped = payload.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            state = str(data.get("state") or data.get("value") or payload)
            attrs = {k: v for k, v in data.items() if k not in {"state"}}
    return SmartDevice(
        device_id=f"mqtt:{prefix}/{kind}/{name}/set",
        name=name.replace("_", " "),
        kind=kind,
        source="mqtt",
        state=state,
        attributes=attrs,
    )
