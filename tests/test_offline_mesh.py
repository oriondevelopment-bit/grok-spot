from grok_spot.mesh import CommandMeshProvider, HttpMeshProvider, MissingMeshProvider, build_mesh_provider
from grok_spot.offline import ConnectivityMonitor, OfflineManager, OfflineTTS, synthesize_offline_tone


def test_missing_mesh_is_honest() -> None:
    provider = build_mesh_provider({"enabled": True})
    assert isinstance(provider, MissingMeshProvider)
    assert provider.available() is False
    reply = provider.query_text("hello")
    assert reply.ok is False
    assert "not installed" in (reply.error or "").lower() or "not installed" in provider.reason.lower()


def test_http_mesh_provider() -> None:
    def request(method, url, payload):
        assert method == "POST"
        assert url.endswith("/v1/query")
        return {"ok": True, "text": f"mesh:{payload.get('text')}"}

    provider = HttpMeshProvider("http://noic.local:7733", request=request)
    reply = provider.query_text("ping")
    assert reply.ok is True
    assert reply.text == "mesh:ping"


def test_command_mesh_and_offline_failover() -> None:
    class Result:
        returncode = 0
        stdout = b"from-node"
        stderr = b""

    provider = CommandMeshProvider(["noic-mesh", "query"], runner=lambda *a, **k: Result())
    assert provider.query_text("hi").text == "from-node"

    monitor = ConnectivityMonitor(probe=lambda: False)
    manager = OfflineManager(monitor, provider, OfflineTTS(backend="tone"), auto_failover=True)
    decision = manager.decide()
    assert decision.online is False
    assert decision.mode == "mesh"
    manager.force_offline = True
    assert manager.decide().reason == "manual offline toggle"


def test_offline_tts_tone_bytes() -> None:
    audio = synthesize_offline_tone(sample_rate=8000)
    assert isinstance(audio, bytes)
    assert len(audio) > 100
