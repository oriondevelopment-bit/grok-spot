# Local-Only / Cloud-Disconnected Mode

The 480×480 face, Settings, and phone UI show a **LOCAL ONLY** badge
(subtitle: **Cloud-Disconnected Mode**) when the outbound allowlist is enabled.
**OFFLINE MESH** (subtitle: **Local-Only Mode**) takes priority during mesh failover.

This is a privacy posture for a rooted Echo Spot 1st gen (`VN94DQ`) running
Linux instead of the original firmware. The allowlist descriptively drops the
Alexa / device-telemetry hostnames that stock firmware used, and keeps xAI/Grok,
NTP, and the local LAN reachable.

Default is **dry-run**. Nothing is applied until you pass `--apply`. The helper
never flushes the global `filter` table; it only creates or deletes
`inet grok_spot`.

```sh
python -m grok_spot.firewall --status
python -m grok_spot.firewall --plan
sh os/firewall/grok-spot-firewall.sh            # print nft plan
sudo sh os/firewall/grok-spot-firewall.sh --apply
sudo sh os/firewall/grok-spot-firewall.sh --flush
```

Inbound from RFC1918 to TCP **8742** (phone UI / Companion HTTP) and **8743**
(Companion WebSocket) is explicitly allowed so `http://grok-spot.local:8742/`
works on the same Wi-Fi.

| Badge | Subtitle | Meaning |
| --- | --- | --- |
| **LOCAL ONLY** | Cloud-Disconnected Mode | Allowlist enabled; Alexa/telemetry probe hosts classify as block |
| **OFFLINE MESH** | Local-Only Mode | Mesh / offline failover is active (takes priority) |

Phone UI: `http://grok-spot.local:8742/` → Local only toggle (writes `firewall.enabled` in `config.yaml`).
