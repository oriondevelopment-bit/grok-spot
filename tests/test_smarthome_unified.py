from grok_spot.homeassistant import HomeAssistantClient
from grok_spot.mqtt_bridge import parse_mqtt_state
from grok_spot.smarthome import SmartHomeController
from grok_spot.tools import ToolRegistry


class FakeHA:
    def __call__(self, method, path, headers, payload):
        if path == "/api/states":
            return [
                {"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Kitchen"}},
                {"entity_id": "switch.kettle", "state": "off", "attributes": {"friendly_name": "Kettle"}},
                {"entity_id": "climate.hall", "state": "heat", "attributes": {"friendly_name": "Hall"}},
                {"entity_id": "lock.front", "state": "locked", "attributes": {"friendly_name": "Front", "via_device": "matter:abc"}},
                {"entity_id": "sensor.temp", "state": "21", "attributes": {"friendly_name": "Temp"}},
            ]
        if path.startswith("/api/services/"):
            return [{"ok": True}]
        if path.startswith("/api/states/"):
            return {"entity_id": path.rsplit("/", 1)[-1], "state": "on", "attributes": {}}
        raise AssertionError(path)


def test_unified_device_kinds(memory, tasks) -> None:
    ha = HomeAssistantClient("http://ha.local", "token", request=FakeHA())
    ctrl = SmartHomeController(ha)
    devices = ctrl.list_devices()
    kinds = {d.kind for d in devices}
    assert kinds == {"light", "plug", "thermostat", "lock", "sensor"}
    lock = next(d for d in devices if d.kind == "lock")
    assert lock.source == "matter"
    result = ctrl.set_state("light.kitchen", "off")
    assert result["ok"] is True
    registry = ToolRegistry(memory, tasks, ha=ha, smarthome=ctrl)
    assert "smarthome_list" in registry.names
    listed = registry.execute("smarthome_list", {"kind": "light"})
    assert listed["devices"][0]["device_id"] == "light.kitchen"


def test_smarthome_disabled() -> None:
    ha = HomeAssistantClient("http://ha.local", "token", request=FakeHA())
    ctrl = SmartHomeController(ha, enabled=False)
    assert ctrl.list_devices() == []
    assert ctrl.set_state("light.kitchen", "on")["ok"] is False


def test_mqtt_state_parser() -> None:
    device = parse_mqtt_state("grok-spot/light/sink/state", '{"state":"on","brightness":12}')
    assert device is not None
    assert device.kind == "light"
    assert device.source == "mqtt"
    assert device.state == "on"
