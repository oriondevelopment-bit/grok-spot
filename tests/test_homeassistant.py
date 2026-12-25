from grok_spot.homeassistant import HomeAssistantClient
from grok_spot.tools import ToolRegistry


class FakeHA:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __call__(self, method, path, headers, payload):
        self.calls.append((method, path, headers, payload))
        if path == "/api/states/light.kitchen":
            return {
                "entity_id": "light.kitchen",
                "state": "on",
                "attributes": {"friendly_name": "Kitchen", "brightness": 180},
                "last_changed": "2026-12-25T12:00:00+00:00",
            }
        if path == "/api/states":
            return [
                {
                    "entity_id": "light.kitchen",
                    "state": "on",
                    "attributes": {"friendly_name": "Kitchen"},
                },
                {
                    "entity_id": "switch.kettle",
                    "state": "off",
                    "attributes": {"friendly_name": "Kettle"},
                },
            ]
        if path.startswith("/api/services/"):
            return [{"entity_id": payload.get("entity_id"), "state": "off"}]
        raise AssertionError(f"unexpected path {path}")


def test_ha_get_state_and_list_entities() -> None:
    fake = FakeHA()
    client = HomeAssistantClient("http://ha.local:8123", "token", request=fake)
    state = client.get_state("light.kitchen")
    assert state["state"] == "on"
    assert state["attributes"]["brightness"] == 180
    lights = client.list_entities("light")
    assert len(lights) == 1
    assert lights[0]["entity_id"] == "light.kitchen"
    assert fake.calls[0][2]["Authorization"] == "Bearer token"


def test_ha_call_service() -> None:
    fake = FakeHA()
    client = HomeAssistantClient("http://ha.local:8123", "token", request=fake)
    result = client.call_service("light", "turn_off", entity_id="light.kitchen", data={"transition": 1})
    assert result["ok"] is True
    method, path, _headers, payload = fake.calls[-1]
    assert method == "POST"
    assert path == "/api/services/light/turn_off"
    assert payload["entity_id"] == "light.kitchen"
    assert payload["transition"] == 1


def test_ha_tools_register_when_client_present(memory, tasks) -> None:
    client = HomeAssistantClient("http://ha.local:8123", "token", request=FakeHA())
    registry = ToolRegistry(memory, tasks, ha=client)
    assert "ha_get_state" in registry.names
    result = registry.execute("ha_get_state", {"entity_id": "light.kitchen"})
    assert result["state"] == "on"
