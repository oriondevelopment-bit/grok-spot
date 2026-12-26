"""Unified smart-home control: Home Assistant, MQTT, Matter-via-HA, and LAN discovery.

Lights, plugs, thermostats, locks, and sensors are addressed through one
device list. Direct Matter commissioning is not implemented here; Matter
devices already joined to Home Assistant (or a python-matter-server HTTP
bridge) are discovered through that hub. See docs/SMART_HOME.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

from grok_spot.homeassistant import HomeAssistantClient

KIND_DOMAINS = {
    "light": ("light",),
    "plug": ("switch", "fan"),
    "thermostat": ("climate",),
    "lock": ("lock",),
    "sensor": ("sensor", "binary_sensor"),
}

DOMAIN_KIND = {domain: kind for kind, domains in KIND_DOMAINS.items() for domain in domains}


@dataclass
class SmartDevice:
    device_id: str
    name: str
    kind: str
    source: str
    state: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "kind": self.kind,
            "source": self.source,
            "state": self.state,
            "attributes": self.attributes,
        }


class MQTTClientLike:
    def publish(self, topic: str, payload: str, retain: bool = False) -> None: ...
    def list_cached(self) -> list[SmartDevice]: ...


class SmartHomeController:
    def __init__(
        self,
        ha: HomeAssistantClient | None = None,
        mqtt: MQTTClientLike | None = None,
        *,
        lan_devices: Callable[[], list[SmartDevice]] | None = None,
        matter_via_ha: bool = True,
        enabled: bool = True,
    ):
        self.ha = ha
        self.mqtt = mqtt
        self._lan_devices = lan_devices
        self.matter_via_ha = matter_via_ha
        self.enabled = enabled

    def list_devices(self, kind: str | None = None) -> list[SmartDevice]:
        if not self.enabled:
            return []
        devices: list[SmartDevice] = []
        if self.ha is not None:
            devices.extend(self._from_ha(kind))
        if self.mqtt is not None:
            for item in self.mqtt.list_cached():
                if kind is None or item.kind == kind:
                    devices.append(item)
        if self._lan_devices is not None:
            for item in self._lan_devices():
                if kind is None or item.kind == kind:
                    devices.append(item)
        return devices

    def _from_ha(self, kind: str | None) -> list[SmartDevice]:
        domains = KIND_DOMAINS.get(kind) if kind else None
        entities: list[dict[str, Any]] = []
        if domains:
            for domain in domains:
                entities.extend(self.ha.list_entities(domain))
        else:
            entities = self.ha.list_entities()
        devices: list[SmartDevice] = []
        for item in entities:
            entity_id = str(item.get("entity_id") or "")
            domain = entity_id.split(".", 1)[0]
            mapped = DOMAIN_KIND.get(domain)
            if mapped is None:
                continue
            attrs = item.get("attributes") or {}
            source = "homeassistant"
            if self.matter_via_ha and _looks_like_matter(entity_id, attrs):
                source = "matter"
            devices.append(
                SmartDevice(
                    device_id=entity_id,
                    name=str(item.get("friendly_name") or attrs.get("friendly_name") or entity_id),
                    kind=mapped,
                    source=source,
                    state=item.get("state"),
                    attributes=attrs if isinstance(attrs, dict) else {},
                )
            )
        return devices

    def get_state(self, device_id: str) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "error": "smart home disabled in Settings"}
        if device_id.startswith("mqtt:"):
            for item in self.mqtt.list_cached() if self.mqtt else []:
                if item.device_id == device_id:
                    return {"ok": True, **item.as_dict()}
            return {"ok": False, "error": f"unknown MQTT device {device_id}"}
        if self.ha is None:
            return {"ok": False, "error": "Home Assistant is not configured"}
        state = self.ha.get_state(device_id)
        domain = device_id.split(".", 1)[0]
        return {
            "ok": True,
            "device_id": device_id,
            "kind": DOMAIN_KIND.get(domain, domain),
            "source": "matter" if _looks_like_matter(device_id, state.get("attributes") or {}) else "homeassistant",
            **state,
        }

    def set_state(
        self,
        device_id: str,
        action: str,
        *,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "error": "smart home disabled in Settings"}
        payload = dict(data or {})
        if device_id.startswith("mqtt:"):
            return self._set_mqtt(device_id, action, payload)
        if self.ha is None:
            return {"ok": False, "error": "Home Assistant is not configured"}
        domain = device_id.split(".", 1)[0]
        service = _ha_service(domain, action, payload)
        if service is None:
            return {"ok": False, "error": f"unsupported action '{action}' for {domain}"}
        result = self.ha.call_service(domain, service, entity_id=device_id, data=payload or None)
        return {"ok": True, "device_id": device_id, "action": action, "result": result}

    def _set_mqtt(self, device_id: str, action: str, data: dict[str, Any]) -> dict[str, Any]:
        if self.mqtt is None:
            return {"ok": False, "error": "MQTT is not configured"}
        topic = device_id.removeprefix("mqtt:")
        command = data.get("payload") or action
        self.mqtt.publish(topic, str(command))
        return {"ok": True, "device_id": device_id, "action": action, "topic": topic}

    def summary(self) -> dict[str, Any]:
        devices = self.list_devices() if self.enabled else []
        counts: dict[str, int] = {}
        for item in devices:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        return {
            "enabled": self.enabled,
            "home_assistant": self.ha is not None,
            "mqtt": self.mqtt is not None,
            "device_count": len(devices),
            "by_kind": counts,
        }


def _looks_like_matter(entity_id: str, attrs: dict[str, Any]) -> bool:
    blob = " ".join(
        str(attrs.get(key) or "")
        for key in ("via_device", "device_class", "attribution", "friendly_name")
    ).lower()
    ident = (entity_id + " " + blob).lower()
    return "matter" in ident or str(attrs.get("via_device") or "").lower().startswith("matter")


def _ha_service(domain: str, action: str, data: dict[str, Any]) -> str | None:
    action = action.lower().strip()
    if domain in {"light", "switch", "fan"}:
        if action in {"on", "turn_on", "open"}:
            return "turn_on"
        if action in {"off", "turn_off", "close"}:
            return "turn_off"
        if action in {"toggle"}:
            return "toggle"
        if action in {"brightness", "dim", "set"} and domain == "light":
            return "turn_on"
    if domain == "lock":
        if action in {"lock", "secured"}:
            return "lock"
        if action in {"unlock", "open"}:
            return "unlock"
    if domain == "climate":
        if action in {"set_temperature", "temperature", "set"}:
            if "temperature" not in data and "value" in data:
                data["temperature"] = data.pop("value")
            return "set_temperature"
        if action in {"set_hvac_mode", "hvac", "mode"}:
            return "set_hvac_mode"
        if action in {"on", "turn_on"}:
            return "turn_on"
        if action in {"off", "turn_off"}:
            return "turn_off"
    return None


def host_from_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    return parsed.hostname
