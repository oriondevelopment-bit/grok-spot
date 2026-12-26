"""Optional Home Assistant REST API client."""

from __future__ import annotations

from typing import Any, Callable

import httpx

RequestFn = Callable[[str, str, dict[str, str], dict[str, Any] | None], Any]


class HomeAssistantClient:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        timeout: float = 8.0,
        request: RequestFn | None = None,
    ):
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self._request = request

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        if self._request is not None:
            return self._request(method, path, self._headers(), payload)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.request(
                method,
                f"{self.url}{path}",
                headers=self._headers(),
                json=payload,
            )
            response.raise_for_status()
            if not response.content:
                return None
            return response.json()

    def get_state(self, entity_id: str) -> dict[str, Any]:
        data = self._call("GET", f"/api/states/{entity_id}")
        if not isinstance(data, dict):
            raise RuntimeError(f"Unexpected Home Assistant state payload for {entity_id}")
        return {
            "entity_id": data.get("entity_id", entity_id),
            "state": data.get("state"),
            "attributes": data.get("attributes") or {},
            "last_changed": data.get("last_changed"),
        }

    def call_service(
        self,
        domain: str,
        service: str,
        entity_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = dict(data or {})
        if entity_id:
            payload["entity_id"] = entity_id
        result = self._call("POST", f"/api/services/{domain}/{service}", payload)
        return {"ok": True, "domain": domain, "service": service, "entity_id": entity_id, "result": result}

    def list_entities(self, domain: str | None = None) -> list[dict[str, Any]]:
        states = self._call("GET", "/api/states")
        if not isinstance(states, list):
            raise RuntimeError("Unexpected Home Assistant states payload")
        entities = []
        for item in states:
            entity_id = str(item.get("entity_id") or "")
            if domain and not entity_id.startswith(f"{domain}."):
                continue
            attrs = item.get("attributes") or {}
            entities.append(
                {
                    "entity_id": entity_id,
                    "state": item.get("state"),
                    "friendly_name": attrs.get("friendly_name") if isinstance(attrs, dict) else None,
                    "attributes": attrs if isinstance(attrs, dict) else {},
                }
            )
        return entities
