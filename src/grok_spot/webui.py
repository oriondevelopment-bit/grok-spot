"""Local phone-browser Settings & Memory UI served from the Companion HTTP server.

Zero build step: static HTML/CSS/vanilla JS next to this module. The handler
in ``companion.py`` mounts these files at ``/`` and ``/ui/``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

WEBUI_DIR = Path(__file__).resolve().parent / "webui"
MIME = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "application/javascript",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


@dataclass
class WebUIContext:
    extra: Callable[[], dict[str, Any]] | None = None
    on_settings: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    get_memory: Callable[[], str] | None = None
    put_memory: Callable[[str, bool], dict[str, Any]] | None = None
    export_bundle: Callable[[], dict[str, Any]] | None = None
    import_bundle: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    get_firewall: Callable[[], dict[str, Any]] | None = None
    get_intercom: Callable[[], dict[str, Any]] | None = None
    drop_in: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def static_bytes(rel: str) -> tuple[bytes, str] | None:
    name = rel.lstrip("/")
    if not name or name == "ui":
        name = "index.html"
    if name.startswith("ui/"):
        name = name[3:]
    path = (WEBUI_DIR / name).resolve()
    try:
        path.relative_to(WEBUI_DIR)
    except ValueError:
        return None
    if not path.is_file():
        return None
    return path.read_bytes(), MIME.get(path.suffix.lower(), "application/octet-stream")


def is_ui_path(path: str) -> bool:
    parsed = urlparse(path).path
    if parsed in {"/", "/ui", "/ui/"}:
        return True
    if parsed.startswith("/ui/"):
        return True
    return parsed in {"/index.html", "/styles.css", "/app.js"}


def handle_api(
    method: str,
    path: str,
    body: dict[str, Any],
    ctx: WebUIContext,
    snapshot: Callable[[], dict[str, Any]],
) -> tuple[int, dict[str, Any]] | None:
    route = urlparse(path).path.rstrip("/") or "/"
    if route in {"/api/status", "/api"}:
        snap = snapshot()
        if ctx.extra:
            snap.update(ctx.extra())
        return 200, snap
    if route == "/api/settings":
        if method == "GET":
            snap = snapshot()
            if ctx.extra:
                snap.update(ctx.extra())
            return 200, {
                "voice": snap.get("voice"),
                "persona": snap.get("persona"),
                "language": snap.get("language"),
                "muted": snap.get("muted"),
                "volume_pct": snap.get("volume_pct"),
                "mesh_mode": snap.get("mesh_mode"),
                "offline": snap.get("offline"),
                "wifi": snap.get("wifi"),
            }
        if method == "POST":
            if not ctx.on_settings:
                return 501, {"ok": False, "error": "settings apply is not wired"}
            return 200, ctx.on_settings(body)
    if route == "/api/memory":
        if method == "GET":
            if not ctx.get_memory:
                return 501, {"ok": False, "error": "memory is not wired"}
            text = ctx.get_memory()
            return 200, {"ok": True, "markdown": text}
        if method in {"POST", "PUT"}:
            if not ctx.put_memory:
                return 501, {"ok": False, "error": "memory is not wired"}
            markdown = str(body.get("markdown") or body.get("text") or "")
            replace = bool(body.get("replace", False))
            return 200, ctx.put_memory(markdown, replace)
    if route == "/api/config/export":
        if not ctx.export_bundle:
            return 501, {"ok": False, "error": "export is not wired"}
        return 200, ctx.export_bundle()
    if route == "/api/config/import":
        if not ctx.import_bundle:
            return 501, {"ok": False, "error": "import is not wired"}
        return 200, ctx.import_bundle(body)
    if route == "/api/firewall":
        if not ctx.get_firewall:
            return 200, {"ok": True, "amazon_blocked": False, "local_only": False, "badge": None}
        return 200, ctx.get_firewall()
    if route == "/api/intercom":
        if method == "GET":
            if not ctx.get_intercom:
                return 200, {"enabled": False, "peers": []}
            return 200, ctx.get_intercom()
        if method == "POST":
            if not ctx.drop_in:
                return 501, {"ok": False, "error": "intercom is not wired"}
            return 200, ctx.drop_in(body)
    if route == "/api/usage":
        extra = ctx.extra() if ctx.extra else {}
        return 200, extra.get("usage") or {}
    return None
