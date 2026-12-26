# Offline / grid-down failover and NOIC mesh

When `api.grok.com` is unreachable (or you tap **MESH ON** on the Spot),
grok-spot leaves the paid realtime socket and:

1. Tries a **NOIC Mesh Node** if one is configured.
2. Optionally starts a **Repeater** command.
3. Speaks a local offline TTS line (piper / espeak-ng / `say` / a short tone).

## What is not in this repository

There is **no proprietary NOIC mesh protocol** here. If the mesh software lives
in another repo, point grok-spot at it. Until then, failover still works: you
get an honest spoken message that the mesh is not installed, plus local timers
and chimes.

## Integration contract

Configure `mesh:` in `config.yaml` (no secrets):

```yaml
mesh:
  enabled: true
  auto_failover: true
  url: http://noic-node.local:7733    # optional HTTP
  node_command: ["noic-mesh", "query"]
  repeater_command: ["noic-mesh", "repeater"]
  plugin: my_noic_pkg:Provider
```

### HTTP node

`POST {url}/v1/query`

```json
{"text": "what's the weather in the bunker"}
```

or PCM16:

```json
{"audio": "<base64 pcm16>", "sample_rate": 24000, "encoding": "pcm16"}
```

Response:

```json
{"ok": true, "text": "Spoken reply", "audio": "<optional base64 pcm16>"}
```

`POST {url}/v1/repeater/start` starts the repeater.

### CLI node

stdin: UTF-8 text, or raw PCM16 with `--pcm16 --rate=24000`. stdout: UTF-8 reply.
Exit 0 on success.

### Python plugin

```python
class Provider:
    name = "noic"
    def available(self) -> bool: ...
    def query_text(self, text: str): ...
    def query_audio(self, pcm16: bytes, sample_rate: int = 24000): ...
    def start_repeater(self) -> dict: ...
```

Advertise `_noic-mesh._tcp.local.` if you want LAN discovery to see the node.

## Manual toggle

Settings → tap title → **MESH ON/OFF**. ON forces the offline/mesh path even if
the internet is up (useful for drills). OFF returns to normal Grok Voice.
