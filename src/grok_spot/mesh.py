"""NOIC Mesh Node / Repeater integration point.

This repository does not vendor a proprietary mesh protocol. If NOIC mesh
software is installed beside grok-spot, wire it here:

- HTTP: ``mesh.url`` (POST /v1/query with PCM16, JSON text/audio back)
- CLI node: ``mesh.node_command`` (stdin PCM16 24 kHz, stdout UTF-8 text)
- CLI repeater: ``mesh.repeater_command``
- Python plugin: ``mesh.plugin`` import path exposing ``MeshProvider``

See docs/OFFLINE_MESH.md for the contract. Until a provider is configured,
failover still works: grok-spot switches to local offline TTS and tells the
user the mesh is not installed.
"""

from __future__ import annotations

import importlib
import json
import logging
import subprocess
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urljoin

import httpx

logger = logging.getLogger("grok_spot.mesh")


@dataclass
class MeshReply:
    text: str
    audio: bytes | None = None
    source: str = "mesh"
    ok: bool = True
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "text": self.text,
            "source": self.source,
            "error": self.error,
            "has_audio": bool(self.audio),
        }


class MeshProvider(Protocol):
    name: str

    def available(self) -> bool: ...
    def query_text(self, text: str) -> MeshReply: ...
    def query_audio(self, pcm16: bytes, sample_rate: int = 24000) -> MeshReply: ...
    def start_repeater(self) -> dict[str, Any]: ...


class MissingMeshProvider:
    """Default provider when NOIC mesh software is not on this device."""

    name = "missing"

    def __init__(self, reason: str | None = None):
        self.reason = reason or (
            "NOIC mesh software is not installed. grok-spot will use local offline "
            "TTS until a mesh.url, mesh.node_command, or mesh.plugin is configured."
        )

    def available(self) -> bool:
        return False

    def query_text(self, text: str) -> MeshReply:
        return MeshReply(text="", ok=False, error=self.reason, source=self.name)

    def query_audio(self, pcm16: bytes, sample_rate: int = 24000) -> MeshReply:
        return self.query_text("")

    def start_repeater(self) -> dict[str, Any]:
        return {"ok": False, "error": self.reason}


class HttpMeshProvider:
    """HTTP contract for a NOIC node: POST {url}/v1/query."""

    name = "http"

    def __init__(self, url: str, *, timeout: float = 12.0, request: Any | None = None):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self._request = request

    def available(self) -> bool:
        return bool(self.url)

    def query_text(self, text: str) -> MeshReply:
        return self._post({"text": text})

    def query_audio(self, pcm16: bytes, sample_rate: int = 24000) -> MeshReply:
        import base64

        return self._post(
            {
                "audio": base64.b64encode(pcm16).decode("ascii"),
                "sample_rate": sample_rate,
                "encoding": "pcm16",
            }
        )

    def start_repeater(self) -> dict[str, Any]:
        try:
            data = self._call("POST", "/v1/repeater/start", {})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        if isinstance(data, dict):
            return {"ok": True, **data}
        return {"ok": True, "result": data}

    def _post(self, payload: dict[str, Any]) -> MeshReply:
        try:
            data = self._call("POST", "/v1/query", payload)
        except Exception as exc:  # noqa: BLE001
            return MeshReply(text="", ok=False, error=str(exc), source=self.name)
        if not isinstance(data, dict):
            return MeshReply(text=str(data), source=self.name)
        audio = data.get("audio")
        raw_audio = None
        if isinstance(audio, str):
            import base64

            try:
                raw_audio = base64.b64decode(audio)
            except Exception:
                raw_audio = None
        return MeshReply(
            text=str(data.get("text") or data.get("reply") or ""),
            audio=raw_audio,
            source=self.name,
            ok=bool(data.get("ok", True)),
            error=data.get("error"),
        )

    def _call(self, method: str, path: str, payload: dict[str, Any]) -> Any:
        url = urljoin(self.url + "/", path.lstrip("/"))
        if self._request is not None:
            return self._request(method, url, payload)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.request(method, url, json=payload)
            response.raise_for_status()
            if not response.content:
                return {}
            return response.json()


class CommandMeshProvider:
    """Shell out to a NOIC node binary. stdin = UTF-8 text or raw PCM, stdout = text."""

    name = "command"

    def __init__(
        self,
        node_command: list[str],
        *,
        repeater_command: list[str] | None = None,
        runner: Any | None = None,
    ):
        self.node_command = list(node_command)
        self.repeater_command = list(repeater_command) if repeater_command else None
        self._runner = runner or subprocess.run

    def available(self) -> bool:
        return bool(self.node_command)

    def query_text(self, text: str) -> MeshReply:
        return self._run(self.node_command, text.encode("utf-8"))

    def query_audio(self, pcm16: bytes, sample_rate: int = 24000) -> MeshReply:
        cmd = [*self.node_command, "--pcm16", f"--rate={sample_rate}"]
        return self._run(cmd, pcm16)

    def start_repeater(self) -> dict[str, Any]:
        if not self.repeater_command:
            return {"ok": False, "error": "mesh.repeater_command is not configured"}
        try:
            result = self._runner(self.repeater_command, capture_output=True, text=True, timeout=15)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        ok = getattr(result, "returncode", 1) == 0
        return {
            "ok": ok,
            "stdout": getattr(result, "stdout", ""),
            "stderr": getattr(result, "stderr", ""),
        }

    def _run(self, command: list[str], stdin: bytes) -> MeshReply:
        try:
            result = self._runner(command, input=stdin, capture_output=True, timeout=20)
        except Exception as exc:  # noqa: BLE001
            return MeshReply(text="", ok=False, error=str(exc), source=self.name)
        stdout = getattr(result, "stdout", b"")
        if isinstance(stdout, bytes):
            text = stdout.decode("utf-8", errors="replace")
        else:
            text = str(stdout)
        code = getattr(result, "returncode", 1)
        if code != 0:
            err = getattr(result, "stderr", "")
            if isinstance(err, bytes):
                err = err.decode("utf-8", errors="replace")
            return MeshReply(text=text.strip(), ok=False, error=str(err).strip() or f"exit {code}", source=self.name)
        return MeshReply(text=text.strip(), source=self.name)


def load_plugin(path: str) -> MeshProvider:
    module_name, _, attr = path.partition(":")
    module = importlib.import_module(module_name)
    target = getattr(module, attr or "Provider")
    provider = target() if callable(target) else target
    return provider


def build_mesh_provider(config: dict[str, Any], *, request: Any | None = None) -> MeshProvider:
    if not config or not config.get("enabled"):
        return MissingMeshProvider("mesh.enabled is false")
    plugin = config.get("plugin")
    if plugin:
        try:
            return load_plugin(str(plugin))
        except Exception as exc:  # noqa: BLE001
            logger.warning("mesh plugin %s failed: %s", plugin, exc)
            return MissingMeshProvider(f"mesh plugin failed: {exc}")
    url = config.get("url") or config.get("node_url")
    if url:
        return HttpMeshProvider(str(url), request=request)
    node_command = config.get("node_command")
    if isinstance(node_command, str):
        node_command = [node_command]
    if node_command:
        repeater = config.get("repeater_command")
        if isinstance(repeater, str):
            repeater = [repeater]
        return CommandMeshProvider(list(node_command), repeater_command=repeater)
    return MissingMeshProvider()


def mesh_status(provider: MeshProvider) -> dict[str, Any]:
    return {
        "provider": getattr(provider, "name", type(provider).__name__),
        "available": bool(provider.available()),
        "missing": isinstance(provider, MissingMeshProvider),
        "reason": getattr(provider, "reason", None),
    }
