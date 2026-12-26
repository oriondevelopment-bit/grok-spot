# Amazon-blocked outbound firewall

A rooted Echo Spot should not keep talking to Alexa. grok-spot ships an
**isolated** outbound allowlist that:

- drops Amazon Alexa / telemetry / ads / AVS hostnames
- allows xAI/Grok (`api.grok.com`, `x.ai`, …), NTP, and RFC1918 / Home Assistant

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

The 480×480 face and Settings show a live badge:

| Badge | Meaning |
| --- | --- |
| **AMAZON BLOCKED** | Firewall policy is enabled and Amazon probe hosts classify as block |
| **OFFLINE MESH** | Mesh / offline failover is active (takes priority) |

Phone UI: `http://grok-spot.local:8742/` → Amazon block toggle (writes `firewall.enabled` in `config.yaml`).
