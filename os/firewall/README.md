# Grok Spot outbound firewall / allowlist

Blocks Amazon Alexa and Fire OS telemetry domains on a rooted Echo Spot while
leaving xAI/Grok, NTP, and local LAN / Home Assistant reachable.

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

The live 480×480 badge reads this policy: **AMAZON BLOCKED** when the firewall
is enabled, **OFFLINE MESH** when mesh failover is active.
