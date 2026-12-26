# Multi-Spot intercom and Home Assistant satellite

## LAN Drop In

Spots on the same Wi-Fi send UDP JSON beacons to `239.255.87.42:8744`
(`{"type":"grok-spot-beacon", ...}`). That is discovery, not a proprietary mesh
protocol. Drop In signaling uses the companion HTTP port.

Nearest-device arbitration: each Spot claims a wake with its mic energy; the
highest energy in a 350 ms window answers (ties break on peer id).

Phone UI lists peers and can send **Drop In nearest**.

## Wyoming / Home Assistant voice satellite

`wyoming.enabled: true` starts a Wyoming satellite (default port **10700**) that
Home Assistant Assist can attach to. Framing is the public Wyoming JSONL+payload
protocol — not a grok-spot invention.

## Custom wake words

```yaml
wake:
  phrases:
    - Hey Grok
    - Hey NOIC
  custom_models:
    hey_grok: /opt/grok-spot/wake/hey_grok.onnx
    hey_noic: /opt/grok-spot/wake/hey_noic.onnx
```

Until those ONNX files exist, openWakeWord keeps using `hey_jarvis` (or whatever
is in `wake.openwakeword.models`). The phrases are still advertised to Wyoming
so HA can show **Hey Grok** / **Hey NOIC**.
