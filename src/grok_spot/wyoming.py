"""Wyoming protocol adapter: Home Assistant voice satellite + custom wake words.

Wyoming is the JSONL+binary framing used by Home Assistant Assist satellites
(https://github.com/rhasspy/wyoming). This module implements the wire format
and a satellite server that HA can attach to. It does not invent a protocol.

Custom wake phrases ``Hey Grok`` and ``Hey NOIC`` are configuration hooks:
they map to openWakeWord model names/paths when those files exist, otherwise
they stay advertised so HA / openWakeWord can load them later.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

logger = logging.getLogger("grok_spot.wyoming")

DEFAULT_PORT = 10700
WAKE_PHRASE_MODELS = {
    "hey grok": "hey_grok",
    "hey noic": "hey_noic",
    "hey jarvis": "hey_jarvis",
}


@dataclass
class WyomingEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    payload: bytes | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.data:
            out["data"] = self.data
        if self.payload:
            out["payload_length"] = len(self.payload)
        return out


def encode_event(event: WyomingEvent) -> bytes:
    header = json.dumps(event.as_dict(), separators=(",", ":")).encode("utf-8") + b"\n"
    if event.payload:
        return header + event.payload
    return header


def decode_event(buffer: bytes) -> tuple[WyomingEvent | None, bytes]:
    """Pull one event from a byte buffer. Returns (event, remainder)."""
    newline = buffer.find(b"\n")
    if newline < 0:
        return None, buffer
    try:
        header = json.loads(buffer[:newline].decode("utf-8"))
    except json.JSONDecodeError:
        return None, buffer[newline + 1 :]
    if not isinstance(header, dict) or "type" not in header:
        return None, buffer[newline + 1 :]
    rest = buffer[newline + 1 :]
    length = int(header.get("payload_length") or 0)
    payload = None
    if length:
        if len(rest) < length:
            return None, buffer
        payload = rest[:length]
        rest = rest[length:]
    return WyomingEvent(type=str(header["type"]), data=dict(header.get("data") or {}), payload=payload), rest


def normalize_phrase(phrase: str) -> str:
    return " ".join(str(phrase).strip().lower().split())


def phrase_to_model(phrase: str) -> str:
    return WAKE_PHRASE_MODELS.get(normalize_phrase(phrase), normalize_phrase(phrase).replace(" ", "_"))


def resolve_wake_models(
    *,
    phrases: Iterable[str] | None = None,
    custom_models: dict[str, str] | None = None,
    openwakeword_models: list[str] | None = None,
) -> dict[str, Any]:
    """Map Hey Grok / Hey NOIC (and extras) to openWakeWord model ids or files.

    Missing custom ONNX files are advertised but not loaded — the hook is the
    config surface; training those models is out of band.
    """
    requested = [str(p) for p in (phrases or ["Hey Grok", "Hey NOIC"])]
    custom = {normalize_phrase(k): v for k, v in (custom_models or {}).items()}
    models: list[str] = []
    advertised: list[dict[str, Any]] = []
    missing: list[str] = []
    for phrase in requested:
        model_id = phrase_to_model(phrase)
        path = custom.get(normalize_phrase(phrase)) or custom.get(model_id)
        if path:
            if Path(path).is_file():
                models.append(str(path))
                advertised.append({"name": model_id, "phrase": phrase, "path": str(path), "ready": True})
            else:
                missing.append(str(path))
                advertised.append({"name": model_id, "phrase": phrase, "path": str(path), "ready": False})
        else:
            advertised.append({"name": model_id, "phrase": phrase, "path": None, "ready": False})
    if openwakeword_models:
        for item in openwakeword_models:
            if item not in models:
                models.append(item)
    if not models and openwakeword_models:
        models = list(openwakeword_models)
    return {
        "phrases": requested,
        "models": models,
        "advertised": advertised,
        "missing_files": missing,
    }


class WyomingSatellite:
    """Minimal Wyoming satellite: describe/info/ping + wake + audio stubs."""

    def __init__(
        self,
        *,
        name: str = "grok-spot",
        host: str = "0.0.0.0",
        port: int = DEFAULT_PORT,
        phrases: list[str] | None = None,
        on_detect: Callable[[str], None] | None = None,
        enabled: bool = True,
    ):
        self.name = name
        self.host = host
        self.port = port
        self.phrases = phrases or ["Hey Grok", "Hey NOIC"]
        self.on_detect = on_detect
        self.enabled = enabled
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def info_event(self) -> WyomingEvent:
        wakes = []
        for phrase in self.phrases:
            wakes.append(
                {
                    "name": phrase_to_model(phrase),
                    "attribution": {"name": "grok-spot", "url": "https://github.com/oriondevelopment-bit/grok-spot"},
                    "installed": True,
                    "description": phrase,
                    "version": "0.3.0",
                }
            )
        return WyomingEvent(
            type="info",
            data={
                "satellite": {
                    "name": self.name,
                    "attribution": {"name": "grok-spot", "url": "https://github.com/oriondevelopment-bit/grok-spot"},
                    "installed": True,
                    "description": "Grok Spot Echo VN94DQ voice satellite",
                    "version": "0.3.0",
                    "area": None,
                    "has_vad": False,
                    "has_wake": True,
                },
                "wake": wakes,
                "asr": [],
                "tts": [],
                "handle": [],
                "intent": [],
            },
        )

    def handle_event(self, event: WyomingEvent) -> list[WyomingEvent]:
        etype = event.type
        if etype == "describe":
            return [self.info_event()]
        if etype == "ping":
            return [WyomingEvent(type="pong")]
        if etype == "detect":
            name = str((event.data or {}).get("name") or phrase_to_model(self.phrases[0]))
            if self.on_detect:
                try:
                    self.on_detect(name)
                except Exception:
                    logger.debug("wyoming on_detect failed", exc_info=True)
            return [WyomingEvent(type="detection", data={"name": name})]
        if etype in {"audio-start", "audio-chunk", "audio-stop", "voice-started", "voice-stopped"}:
            return []
        if etype == "transcript":
            return [WyomingEvent(type="success")]
        return [WyomingEvent(type="error", data={"text": f"unsupported wyoming event {etype}"})]

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "phrases": list(self.phrases),
            "protocol": "wyoming",
        }

    def start(self) -> None:
        if not self.enabled:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.listen(4)
            sock.settimeout(0.4)
            self.port = int(sock.getsockname()[1])
            self._sock = sock
        except OSError as exc:
            logger.warning("wyoming satellite not started: %s", exc)
            return
        self._thread = threading.Thread(target=self._accept_loop, name="grok-spot-wyoming", daemon=True)
        self._thread.start()
        logger.info("wyoming satellite on %s:%s", self.host, self.port)

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def _accept_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                conn, _addr = sock.accept()
            except (TimeoutError, socket.timeout, OSError):
                continue
            threading.Thread(target=self._client_loop, args=(conn,), daemon=True).start()

    def _client_loop(self, conn: socket.socket) -> None:
        buf = b""
        try:
            conn.settimeout(0.5)
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(4096)
                except (TimeoutError, socket.timeout):
                    continue
                if not chunk:
                    break
                buf += chunk
                while True:
                    event, buf = decode_event(buf)
                    if event is None:
                        break
                    for reply in self.handle_event(event):
                        conn.sendall(encode_event(reply))
        except OSError:
            logger.debug("wyoming client dropped", exc_info=True)
        finally:
            try:
                conn.close()
            except OSError:
                pass
