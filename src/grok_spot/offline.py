"""Internet watchdog, grid-down failover, and local offline TTS."""

from __future__ import annotations

import logging
import os
import shutil
import socket
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from grok_spot.mesh import MeshProvider, MeshReply, MissingMeshProvider, mesh_status

logger = logging.getLogger("grok_spot.offline")

ProbeFn = Callable[[], bool]


def probe_tcp(host: str, port: int = 443, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@dataclass
class FailoverDecision:
    online: bool
    mode: str  # online | mesh | local_tts
    reason: str
    mesh_available: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "online": self.online,
            "mode": self.mode,
            "reason": self.reason,
            "mesh_available": self.mesh_available,
        }


class ConnectivityMonitor:
    def __init__(
        self,
        host: str = "api.grok.com",
        port: int = 443,
        timeout: float = 3.0,
        probe: ProbeFn | None = None,
    ):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._probe = probe
        self.last_online = True

    def internet_available(self) -> bool:
        if self._probe is not None:
            self.last_online = bool(self._probe())
            return self.last_online
        self.last_online = probe_tcp(self.host, self.port, self.timeout)
        return self.last_online


class OfflineTTS:
    """Local spoken fallback. Prefers piper, then espeak-ng / espeak / say / powershell."""

    def __init__(self, backend: str = "auto", voice: str | None = None, runner: Any | None = None):
        self.backend = backend
        self.voice = voice
        self._runner = runner or subprocess.run

    def resolved_backend(self) -> str:
        if self.backend != "auto":
            return self.backend
        for name in ("piper", "espeak-ng", "espeak", "say"):
            if shutil.which(name):
                return name
        if os.name == "nt":
            return "powershell"
        return "tone"

    def speak_command(self, text: str) -> list[str] | None:
        backend = self.resolved_backend()
        if backend == "piper":
            cmd = ["piper", "--output_raw"]
            if self.voice:
                cmd.extend(["-m", self.voice])
            return cmd
        if backend in {"espeak-ng", "espeak"}:
            cmd = [backend, "-s", "160", "--stdout", text]
            if self.voice:
                cmd.extend(["-v", self.voice])
            return cmd
        if backend == "say":
            cmd = ["say", text]
            if self.voice:
                cmd.extend(["-v", self.voice])
            return cmd
        return None

    def synthesize(self, text: str, sample_rate: int = 24000) -> bytes:
        backend = self.resolved_backend()
        command = self.speak_command(text)
        if command and self._runner is not None:
            try:
                result = self._runner(command, capture_output=True, timeout=20, input=None)
                stdout = getattr(result, "stdout", b"")
                if isinstance(stdout, bytes) and stdout:
                    return stdout
            except Exception as exc:  # noqa: BLE001
                logger.warning("offline TTS backend %s failed: %s", backend, exc)
        return synthesize_offline_tone(sample_rate=sample_rate, text=text)

    def fallback_phrase(self, *, mesh_available: bool) -> str:
        if mesh_available:
            return "Internet is down. Switching to the NOIC mesh."
        return (
            "Internet is down. NOIC mesh is not installed on this device. "
            "I can still chime and take local timers."
        )


def synthesize_offline_tone(
    sample_rate: int = 24000,
    *,
    text: str = "",
    duration: float = 0.55,
) -> bytes:
    """Short descending tone used when no local TTS binary is present."""
    t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)
    freq = 520.0 if "mesh" in text.lower() else 440.0
    wave = np.sin(2 * np.pi * freq * t) * np.exp(-3.0 * t)
    samples = np.clip(wave * 0.28, -1.0, 1.0)
    return (samples * 32767.0).astype(np.int16).tobytes()


class OfflineManager:
    def __init__(
        self,
        monitor: ConnectivityMonitor,
        mesh: MeshProvider,
        tts: OfflineTTS,
        *,
        auto_failover: bool = True,
        force_offline: bool = False,
    ):
        self.monitor = monitor
        self.mesh = mesh
        self.tts = tts
        self.auto_failover = auto_failover
        self.force_offline = force_offline

    def decide(self) -> FailoverDecision:
        if self.force_offline:
            mesh_ok = self.mesh.available()
            return FailoverDecision(
                online=False,
                mode="mesh" if mesh_ok else "local_tts",
                reason="manual offline toggle",
                mesh_available=mesh_ok,
            )
        if not self.auto_failover:
            online = self.monitor.internet_available()
            return FailoverDecision(
                online=online,
                mode="online" if online else "local_tts",
                reason="auto failover disabled",
                mesh_available=self.mesh.available(),
            )
        if self.monitor.internet_available():
            return FailoverDecision(
                online=True,
                mode="online",
                reason="internet reachable",
                mesh_available=self.mesh.available(),
            )
        mesh_ok = self.mesh.available()
        return FailoverDecision(
            online=False,
            mode="mesh" if mesh_ok else "local_tts",
            reason="internet unreachable",
            mesh_available=mesh_ok,
        )

    def handle_query_text(self, text: str) -> MeshReply:
        decision = self.decide()
        if decision.mode == "mesh":
            reply = self.mesh.query_text(text)
            if reply.ok:
                return reply
        phrase = self.tts.fallback_phrase(mesh_available=decision.mesh_available)
        audio = self.tts.synthesize(phrase)
        return MeshReply(text=phrase, audio=audio, source="local_tts", ok=True)

    def status(self) -> dict[str, Any]:
        decision = self.decide()
        payload = decision.as_dict()
        payload["auto_failover"] = self.auto_failover
        payload["force_offline"] = self.force_offline
        payload["mesh"] = mesh_status(self.mesh)
        payload["tts_backend"] = self.tts.resolved_backend()
        payload["missing_mesh"] = isinstance(self.mesh, MissingMeshProvider)
        return payload
