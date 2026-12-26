from grok_spot.intercom import IntercomMesh, WakeArbiter
from grok_spot.wyoming import (
    WyomingEvent,
    WyomingSatellite,
    decode_event,
    encode_event,
    phrase_to_model,
    resolve_wake_models,
)


def test_wake_arbitration_highest_energy_wins() -> None:
    arb = WakeArbiter("alpha", window=1.0)
    arb.claim("beta", 0.2, ts=0.0)
    arb.claim("gamma", 0.9, ts=0.0)
    assert arb.winner(0.4, now=0.1) == "gamma"
    # Equal energy: stable id order.
    arb2 = WakeArbiter("b-spot", window=1.0)
    arb2.claim("a-spot", 0.5, ts=0.0)
    assert arb2.winner(0.5, now=0.1) == "a-spot"


def test_beacon_ingest_and_drop_in() -> None:
    mesh = IntercomMesh(hostname="kitchen", enabled=True, peer_id="kitchen1")
    other = mesh.ingest_beacon(
        {
            "type": "grok-spot-beacon",
            "id": "lounge1",
            "hostname": "lounge",
            "ip": "192.168.1.20",
            "http_port": 8742,
            "audio_energy": 0.8,
        },
        ("192.168.1.20", 8744),
    )
    assert other is not None
    assert mesh.nearest().hostname == "lounge"
    invite = mesh.invite("lounge1")
    assert invite.status == "pending"
    accepted = mesh.handle_invite({"invite_id": invite.invite_id, "status": "accepted"})
    assert accepted.status == "accepted"
    snap = mesh.status()
    assert snap["peer_id"] == "kitchen1"
    assert len(snap["peers"]) == 1


def test_wyoming_framing_and_info() -> None:
    event = WyomingEvent(type="audio-chunk", data={"rate": 16000}, payload=b"\x01\x02")
    blob = encode_event(event)
    decoded, rest = decode_event(blob)
    assert rest == b""
    assert decoded is not None
    assert decoded.type == "audio-chunk"
    assert decoded.payload == b"\x01\x02"
    sat = WyomingSatellite(name="grok-spot", phrases=["Hey Grok", "Hey NOIC"])
    replies = sat.handle_event(WyomingEvent(type="describe"))
    assert replies[0].type == "info"
    names = [item["name"] for item in replies[0].data["wake"]]
    assert "hey_grok" in names
    assert "hey_noic" in names
    ping = sat.handle_event(WyomingEvent(type="ping"))
    assert ping[0].type == "pong"


def test_hey_grok_hey_noic_hook(tmp_path) -> None:
    assert phrase_to_model("Hey Grok") == "hey_grok"
    assert phrase_to_model("Hey NOIC") == "hey_noic"
    missing = tmp_path / "hey_grok.onnx"
    resolved = resolve_wake_models(
        phrases=["Hey Grok", "Hey NOIC"],
        custom_models={"hey_grok": str(missing)},
        openwakeword_models=["hey_jarvis"],
    )
    assert "hey_jarvis" in resolved["models"]
    assert str(missing) in resolved["missing_files"]
    assert resolved["advertised"][0]["phrase"] == "Hey Grok"
