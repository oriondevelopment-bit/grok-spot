from pathlib import Path

from grok_spot.bundle import contains_secrets, export_bundle, import_bundle
from grok_spot.companion import CompanionHub, CompanionServer
from grok_spot.spot_settings import SECRET_KEYS
from grok_spot.webui import WebUIContext, is_ui_path, static_bytes
from grok_spot.watcher import get_json, post_json


def test_static_webui_is_vanilla() -> None:
    index = static_bytes("index.html")
    css = static_bytes("ui/styles.css")
    js = static_bytes("/ui/app.js")
    assert index and css and js
    html = index[0].decode("utf-8")
    assert "GROK SPOT" in html
    assert "webpack" not in html
    assert is_ui_path("/")
    assert is_ui_path("/ui/app.js")


def test_export_bundle_strips_secrets() -> None:
    raw = {
        "voice": {"name": "Leo"},
        "api_key": "sk-secret",
        "home_assistant": {"ha_token": "tok"},
        "persona": {"preset": "jarvis"},
    }
    bundle = export_bundle(raw, memory_markdown="# hi\n")
    assert bundle["grok_spot_bundle"] == 1
    assert bundle["config"]["voice"]["name"] == "Leo"
    assert "api_key" not in bundle["config"]
    assert "ha_token" not in str(bundle)
    assert contains_secrets(bundle) is False
    merged = import_bundle({"persona": {"preset": "snarky"}}, bundle)
    assert merged["persona"]["preset"] == "jarvis"
    assert merged["voice"]["name"] == "Leo"
    assert "api_key" not in merged
    assert "ha_token" in SECRET_KEYS


def test_webui_settings_and_memory_http(tmp_path: Path) -> None:
    hub = CompanionHub()
    applied: list[dict] = []
    memory = {"text": "# Grok Spot Memory\n\n## People\n\n### Pat\nnotes: tea\n"}

    def on_settings(patch):
        applied.append(patch)
        if patch.get("persona"):
            hub.update_status(persona=patch["persona"])
        return {"ok": True, "persona": hub.persona}

    ctx = WebUIContext(
        extra=lambda: {"usage": {"remaining_minutes": 12, "fraction_used": 0.2}, "firewall": {"badge": "LOCAL ONLY", "amazon_blocked": True, "local_only": True, "enabled": True}},
        on_settings=on_settings,
        get_memory=lambda: memory["text"],
        put_memory=lambda text, replace: memory.update(text=text) or {"ok": True, "replace": replace},
        export_bundle=lambda: export_bundle({"voice": {"name": "Ara"}, "xai_api_key": "nope"}),
        import_bundle=lambda body: {"ok": True, "imported": True},
        get_firewall=lambda: {"badge": "LOCAL ONLY", "amazon_blocked": True, "local_only": True},
        get_intercom=lambda: {"enabled": True, "peers": []},
        drop_in=lambda payload: {"ok": True, "invite_id": "abc"},
    )
    server = CompanionServer(hub, host="127.0.0.1", port=0, mdns=False, webui=ctx)
    server.start()
    try:
        url = f"http://127.0.0.1:{server.port}"
        from urllib.request import Request, urlopen

        html = urlopen(Request(url + "/", headers={"Accept": "text/html"}), timeout=5).read().decode("utf-8")
        assert "GROK SPOT" in html
        status = get_json(f"{url}/api/status")
        assert status["firewall"]["badge"] == "LOCAL ONLY"
        html_lower = html.lower()
        assert "amazon blocked" not in html_lower
        assert "LOCAL ONLY" in html
        posted = post_json(f"{url}/api/settings", {"persona": "jarvis"})
        assert posted["ok"] is True
        assert applied[0]["persona"] == "jarvis"
        mem = get_json(f"{url}/api/memory")
        assert "Pat" in mem["markdown"]
        bundle = get_json(f"{url}/api/config/export")
        assert "xai_api_key" not in str(bundle).lower()
        assert "nope" not in str(bundle)
    finally:
        server.stop()
