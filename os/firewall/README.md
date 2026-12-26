# Grok Spot outbound firewall / allowlist

Local-Only / Cloud-Disconnected outbound allowlist for a rooted Echo Spot 1st gen.
Descriptively drops Alexa / Fire OS telemetry hostnames that stock firmware used,
while leaving xAI/Grok, NTP, and local LAN / Home Assistant reachable.

**Default is dry-run.** The helper never flushes iptables/nftables globally. It
only creates or deletes the isolated table `inet grok_spot`.

```sh
sh os/firewall/grok-spot-firewall.sh            # print planned nft rules
sh os/firewall/status.sh                        # is the table present?
sudo sh os/firewall/grok-spot-firewall.sh --apply
sudo sh os/firewall/grok-spot-firewall.sh --flush
```

Python status (no root, no apply):

```sh
python -m grok_spot.firewall --status
python -m grok_spot.firewall --plan
```

Lists:

| File | Purpose |
| --- | --- |
| `allowlist.yaml` | api.grok.com, x.ai, NTP, RFC1918, homeassistant.local |
| `blocklist.yaml` | Alexa AVS, device-metrics, amazon-adsystem, amazonaws |

The live 480×480 badge reads this policy: **LOCAL ONLY** (Cloud-Disconnected Mode)
when the firewall is enabled, **OFFLINE MESH** (Local-Only Mode) when mesh
failover is active.

Inbound TCP **8742** / **8743** from RFC1918 is allowed so a phone or Mac on the
same Wi-Fi can open `http://grok-spot.local:8742/`.
