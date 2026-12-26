"""Live Agent Companion Mode: HTTP + WebSocket status hub on grok-spot.local."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import urlparse

from grok_spot.webui import WebUIContext, handle_api, is_ui_path, static_bytes

logger = logging.getLogger("grok_spot.companion")

DEFAULT_PORT = 8742


@dataclass
class CompanionStep:
    id: str
    title: str
    status: str = "running"  # running | done | error
    detail: str = ""
    ts: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "ts": self.ts,
        }


class CompanionHub:
    """In-memory companion state shared by HTTP, WebSocket, UI, and the daemon."""

    def __init__(self, hostname: str = "grok-spot"):
        self.hostname = hostname
        self.lock = threading.Lock()
        self.mode = "idle"
        self.caption = ""
        self.persona = "snarky"
        self.voice = "Ara"
        self.muted = False
        self.language = "English"
        self.offline = False
        self.mesh_mode = False
        self.wifi = "offline"
        self.volume_pct = 60
        self.wink_until = 0.0
        self.steps: list[CompanionStep] = []
        self._seq = 0
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self.on_complete: Callable[[CompanionStep], None] | None = None

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            wink = time.monotonic() < self.wink_until
            steps = [step.as_dict() for step in self.steps[-12:]]
            active = next((s.as_dict() for s in reversed(self.steps) if s.status == "running"), None)
            return {
                "hostname": self.hostname,
                "mode": "wink" if wink else self.mode,
                "caption": self.caption,
                "persona": self.persona,
                "voice": self.voice,
                "muted": self.muted,
                "language": self.language,
                "offline": self.offline,
                "mesh_mode": self.mesh_mode,
                "wifi": self.wifi,
                "volume_pct": self.volume_pct,
                "wink": wink,
                "companion": {
                    "active": active,
                    "steps": steps,
                    "busy": any(s.status == "running" for s in self.steps),
                },
            }

    def update_status(self, **kwargs: Any) -> None:
        with self.lock:
            for key, value in kwargs.items():
                if hasattr(self, key) and key not in {"lock", "steps", "_listeners", "on_complete"}:
                    setattr(self, key, value)
        self._broadcast()

    def add_listener(self, fn: Callable[[dict[str, Any]], None]) -> None:
        self._listeners.append(fn)

    def _broadcast(self) -> None:
        snap = self.snapshot()
        for fn in list(self._listeners):
            try:
                fn(snap)
            except Exception:
                logger.debug("companion listener failed", exc_info=True)

    def push_step(self, title: str, *, status: str = "running", detail: str = "", step_id: str | None = None) -> CompanionStep:
        with self.lock:
            self._seq += 1
            ident = step_id or f"step-{self._seq}"
            existing = next((s for s in self.steps if s.id == ident), None)
            if existing:
                existing.title = title
                existing.status = status
                existing.detail = detail
                existing.ts = time.time()
                step = existing
            else:
                step = CompanionStep(id=ident, title=title, status=status, detail=detail)
                self.steps.append(step)
                self.steps = self.steps[-40:]
            self.mode = "companion" if status == "running" else self.mode
            self.caption = title
        self._broadcast()
        if status in {"done", "error"}:
            self.complete(step)
        return step

    def complete(self, step: CompanionStep | None = None, *, wink_seconds: float = 1.6) -> None:
        with self.lock:
            if step is None and self.steps:
                step = self.steps[-1]
                step.status = "done"
            self.wink_until = time.monotonic() + wink_seconds
            self.mode = "wink"
            if step:
                self.caption = step.title
        self._broadcast()
        if step and self.on_complete:
            try:
                self.on_complete(step)
            except Exception:
                logger.debug("companion on_complete failed", exc_info=True)

    def handle_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        event_type = str(payload.get("type") or payload.get("event") or "step")
        if event_type in {"step", "progress"}:
            step = self.push_step(
                str(payload.get("title") or payload.get("step") or "Working"),
                status=str(payload.get("status") or "running"),
                detail=str(payload.get("detail") or payload.get("message") or ""),
                step_id=payload.get("id"),
            )
            return {"ok": True, "step": step.as_dict()}
        if event_type in {"done", "complete", "finished"}:
            title = str(payload.get("title") or payload.get("step") or "Done")
            step = self.push_step(title, status="done", detail=str(payload.get("detail") or ""))
            return {"ok": True, "step": step.as_dict(), "wink": True}
        if event_type == "status":
            allowed = {k: payload[k] for k in ("mode", "caption", "persona", "voice", "muted") if k in payload}
            if allowed:
                self.update_status(**allowed)
            return {"ok": True}
        return {"ok": False, "error": f"unknown companion event '{event_type}'"}


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def make_handler(
    hub: CompanionHub,
    extra: Callable[[], dict[str, Any]] | None = None,
    webui: WebUIContext | None = None,
):
    class CompanionHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            logger.debug("companion http: " + fmt, *args)

        def _send(self, code: int, payload: dict[str, Any], content_type: str = "application/json") -> None:
            body = _json_bytes(payload) if content_type.endswith("json") else str(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            charset = "" if content_type.startswith("image/") else "; charset=utf-8"
            self.send_header("Content-Type", f"{content_type}{charset}")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _api(self, method: str, body: dict[str, Any] | None = None) -> bool:
            if webui is None:
                return False
            if body is None:
                body = {} if method == "GET" else self._read_json()
            result = handle_api(method, self.path, body, webui, hub.snapshot)
            if result is None:
                return False
            code, payload = result
            self._send(code, payload)
            return True

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return {}
            return data if isinstance(data, dict) else {}

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if webui is not None and is_ui_path(self.path) and path not in {"/status"}:
                static = static_bytes("index.html" if path in {"/", "/ui", "/ui/"} else path)
                if static:
                    self._send_bytes(200, static[0], static[1])
                    return
            if self._api("GET"):
                return
            if path in {"/", "/status"}:
                snap = hub.snapshot()
                if extra:
                    snap.update(extra())
                self._send(200, snap)
                return
            if path == "/health":
                self._send(200, {"ok": True, "service": "grok-spot"})
                return
            if path == "/usage":
                payload = extra() if extra else {}
                self._send(200, payload.get("usage") or {"source": "local_estimate"})
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_PUT(self) -> None:  # noqa: N802
            payload = self._read_json()
            if self._api("PUT", payload):
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            payload = self._read_json()
            if self._api("POST", payload):
                return
            path = urlparse(self.path).path
            if path in {"/companion/events", "/events", "/companion"}:
                self._send(200, hub.handle_event(payload))
                return
            if path in {"/companion/complete", "/complete"}:
                if payload.get("title") or payload.get("step"):
                    hub.handle_event({"type": "done", **payload})
                else:
                    hub.complete()
                self._send(200, {"ok": True, "wink": True})
                return
            self._send(404, {"ok": False, "error": "not found"})

    return CompanionHandler


class CompanionServer:
    def __init__(
        self,
        hub: CompanionHub,
        *,
        host: str = "0.0.0.0",
        port: int = DEFAULT_PORT,
        extra: Callable[[], dict[str, Any]] | None = None,
        mdns: bool = False,
        webui: WebUIContext | None = None,
    ):
        self.hub = hub
        self.host = host
        self.port = port
        self.extra = extra
        self.mdns = mdns
        self.webui = webui
        self.httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._zeroconf = None
        self._ws_thread: threading.Thread | None = None
        self._ws_stop = threading.Event()

    def start(self) -> None:
        handler = make_handler(self.hub, self.extra, self.webui)
        self.httpd = ThreadingHTTPServer((self.host, self.port), handler)
        self.port = int(self.httpd.server_address[1])
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="grok-spot-http", daemon=True)
        self._thread.start()
        self._start_ws()
        if self.mdns:
            self._register_mdns()
        logger.info("companion listening on http://%s:%s (hostname %s.local)", self.host, self.port, self.hub.hostname)

    def stop(self) -> None:
        self._ws_stop.set()
        if self.httpd:
            self.httpd.shutdown()
        if self._zeroconf is not None:
            try:
                self._zeroconf.close()
            except Exception:
                pass

    def _start_ws(self) -> None:
        try:
            import asyncio
            import websockets
        except Exception:
            logger.info("websockets not available; companion HTTP only")
            return

        hub = self.hub
        stop = self._ws_stop
        port = self.port + 1
        self.ws_port = port

        async def handler(websocket: Any) -> None:
            queue: list[dict[str, Any]] = []

            def listen(snap: dict[str, Any]) -> None:
                queue.append(snap)

            hub.add_listener(listen)
            await websocket.send(json.dumps(hub.snapshot()))
            while not stop.is_set():
                try:
                    raw = await asyncio.wait_for(websocket.recv(), timeout=0.2)
                except asyncio.TimeoutError:
                    raw = None
                except Exception:
                    break
                if raw:
                    try:
                        payload = json.loads(raw) if isinstance(raw, str) else {}
                    except json.JSONDecodeError:
                        payload = {}
                    if isinstance(payload, dict):
                        hub.handle_event(payload)
                while queue:
                    await websocket.send(json.dumps(queue.pop(0)))

        def run() -> None:
            async def main() -> None:
                async with websockets.serve(handler, self.host, port):
                    while not stop.is_set():
                        await asyncio.sleep(0.2)

            try:
                asyncio.run(main())
            except Exception:
                logger.debug("companion websocket server stopped", exc_info=True)

        self._ws_thread = threading.Thread(target=run, name="grok-spot-ws", daemon=True)
        self._ws_thread.start()

    def _register_mdns(self) -> None:
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:
            logger.info("zeroconf not installed; skip grok-spot.local advertisement")
            return
        ip = _local_ip()
        info = ServiceInfo(
            "_http._tcp.local.",
            f"{self.hub.hostname}._http._tcp.local.",
            addresses=[socket.inet_aton(ip)],
            port=self.port,
            properties={"path": "/status", "ws": str(getattr(self, "ws_port", self.port + 1))},
            server=f"{self.hub.hostname}.local.",
        )
        zc = Zeroconf()
        zc.register_service(info)
        self._zeroconf = zc


def _local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"
