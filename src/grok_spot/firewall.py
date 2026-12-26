"""Outbound firewall / allowlist policy for a Grok Spot.

Dry-run and non-destructive by default. The on-device helper lives in
``os/firewall/`` and only ever touches nftables table ``inet grok_spot``.
This module classifies hosts, builds a plan, and reports a live privacy badge.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

NFT_FAMILY = "inet"
NFT_TABLE = "grok_spot"

DEFAULT_ALLOW_HOSTS = (
    "api.grok.com",
    "grok.com",
    "assets.grok.com",
    "x.ai",
    "api.x.ai",
    "consents.x.ai",
    "pool.ntp.org",
    "time.cloudflare.com",
    "time.google.com",
    "time.nist.gov",
    "homeassistant.local",
    "grok-spot.local",
    "localhost",
)

DEFAULT_ALLOW_CIDRS = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
)

DEFAULT_BLOCK_HOSTS = (
    "alexa.amazon.com",
    "avs-alexa-na.amazon.com",
    "avs-alexa-eu.amazon.com",
    "avs-alexa-fe.amazon.com",
    "pitangui.amazon.com",
    "layla.amazon.com",
    "anaconda.amazon.com",
    "device-metrics-us.amazon.com",
    "device-metrics-us-2.amazon.com",
    "dcape-na.amazon.com",
    "unagi-na.amazon.com",
    "todo-ta-g7g.amazon.com",
    "pindorama-na.amazon.com",
    "kindle-time.amazon.com",
    "ntp-g7g.amazon.com",
    "softwareupdates.amazon.com",
    "amazon-adsystem.com",
    "s.amazon-adsystem.com",
    "fls-na.amazon.com",
    "mads.amazon-adsystem.com",
    "aax.amazon-adsystem.com",
    "api.amazon.com",
    "api.amazonalexa.com",
    "amazonaws.com",
    "rum.live.rms.amazonaws.com",
)

DEFAULT_BLOCK_SUFFIXES = (
    ".amazon.com",
    ".amazonaws.com",
    ".amazon-adsystem.com",
    ".amazonalexa.com",
    ".amazon.dev",
)

AMAZON_PROBE_HOSTS = (
    "alexa.amazon.com",
    "device-metrics-us.amazon.com",
    "avs-alexa-na.amazon.com",
    "api.amazon.com",
)

XAI_PROBE_HOSTS = (
    "api.grok.com",
    "x.ai",
)


def _repo_firewall_dir() -> Path | None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "os" / "firewall"
        if candidate.is_dir():
            return candidate
    return None


def _as_host_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        hosts: list[str] = []
        for item in value.values():
            hosts.extend(_as_host_list(item))
        return hosts
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip() and not item.strip().startswith("#"):
            token = item.strip()
            if "/" not in token:
                out.append(token.lower().rstrip("."))
        elif isinstance(item, (list, dict)):
            out.extend(_as_host_list(item))
    return out


def _as_cidr_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, dict):
        cidrs: list[str] = []
        nested = value.get("cidrs") or value.get("local", {}).get("cidrs") if isinstance(value.get("local"), dict) else value.get("cidrs")
        if nested:
            return _as_cidr_list(nested)
        for item in value.values():
            cidrs.extend(_as_cidr_list(item))
        return cidrs
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and "/" in item:
            out.append(item.strip())
    return out


def load_yaml_lists(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def bundled_lists() -> tuple[list[str], list[str], list[str], list[str]]:
    """Return (allow_hosts, allow_cidrs, block_hosts, block_suffixes)."""
    allow_hosts = list(DEFAULT_ALLOW_HOSTS)
    allow_cidrs = list(DEFAULT_ALLOW_CIDRS)
    block_hosts = list(DEFAULT_BLOCK_HOSTS)
    block_suffixes = list(DEFAULT_BLOCK_SUFFIXES)
    bundled = _repo_firewall_dir()
    if bundled:
        allow = load_yaml_lists(bundled / "allowlist.yaml")
        block = load_yaml_lists(bundled / "blocklist.yaml")
        extra_allow = _as_host_list(allow)
        extra_cidrs = _as_cidr_list(allow.get("local") if isinstance(allow.get("local"), dict) else allow)
        extra_block = _as_host_list({k: v for k, v in block.items() if k != "suffixes"})
        extra_suffix = [str(s).lower() for s in (block.get("suffixes") or [])]
        for host in extra_allow:
            if host not in allow_hosts:
                allow_hosts.append(host)
        for cidr in extra_cidrs:
            if cidr not in allow_cidrs:
                allow_cidrs.append(cidr)
        for host in extra_block:
            if host not in block_hosts:
                block_hosts.append(host)
        for suffix in extra_suffix:
            if suffix not in block_suffixes:
                block_suffixes.append(suffix)
    return allow_hosts, allow_cidrs, block_hosts, block_suffixes


def normalize_host(host: str) -> str:
    return host.strip().lower().rstrip(".")


def host_matches_suffix(host: str, suffixes: Iterable[str]) -> bool:
    name = normalize_host(host)
    for suffix in suffixes:
        token = suffix.lower()
        if not token.startswith("."):
            token = "." + token
        if name.endswith(token) or name == token.lstrip("."):
            return True
    return False


def ip_in_cidrs(addr: str, cidrs: Iterable[str]) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    for cidr in cidrs:
        try:
            if ip in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


@dataclass
class FirewallPolicy:
    enabled: bool = True
    mode: str = "dry-run"  # dry-run | enforce
    allow_hosts: list[str] = field(default_factory=lambda: list(DEFAULT_ALLOW_HOSTS))
    allow_cidrs: list[str] = field(default_factory=lambda: list(DEFAULT_ALLOW_CIDRS))
    block_hosts: list[str] = field(default_factory=lambda: list(DEFAULT_BLOCK_HOSTS))
    block_suffixes: list[str] = field(default_factory=lambda: list(DEFAULT_BLOCK_SUFFIXES))
    extra_allow_hosts: list[str] = field(default_factory=list)

    @classmethod
    def from_config(cls, raw: dict[str, Any] | None = None) -> FirewallPolicy:
        allow_hosts, allow_cidrs, block_hosts, block_suffixes = bundled_lists()
        cfg = raw or {}
        extra_allow = [normalize_host(h) for h in (cfg.get("allow_hosts") or [])]
        extra_cidrs = list(cfg.get("allow_cidrs") or [])
        extra_block = [normalize_host(h) for h in (cfg.get("block_hosts") or [])]
        extra_suffix = [str(s).lower() for s in (cfg.get("block_suffixes") or [])]
        ha_host = cfg.get("home_assistant_host")
        if ha_host:
            extra_allow.append(normalize_host(str(ha_host)))
        return cls(
            enabled=bool(cfg.get("enabled", True)),
            mode=str(cfg.get("mode") or "dry-run").lower(),
            allow_hosts=list(dict.fromkeys(allow_hosts + extra_allow)),
            allow_cidrs=list(dict.fromkeys(allow_cidrs + extra_cidrs)),
            block_hosts=list(dict.fromkeys(block_hosts + extra_block)),
            block_suffixes=list(dict.fromkeys(block_suffixes + extra_suffix)),
            extra_allow_hosts=extra_allow,
        )

    def classify_host(self, host: str) -> str:
        """Return allow, block, or unknown."""
        name = normalize_host(host)
        if not name:
            return "unknown"
        try:
            ipaddress.ip_address(name)
            if ip_in_cidrs(name, self.allow_cidrs):
                return "allow"
            return "unknown"
        except ValueError:
            pass
        if name in {normalize_host(h) for h in self.allow_hosts}:
            return "allow"
        if name in {normalize_host(h) for h in self.block_hosts}:
            return "block"
        if host_matches_suffix(name, self.block_suffixes):
            # Explicit allow wins over suffix block (e.g. a future amazon-hosted allow).
            if name in {normalize_host(h) for h in self.allow_hosts}:
                return "allow"
            return "block"
        return "unknown"

    def amazon_would_be_blocked(self) -> bool:
        if not self.enabled:
            return False
        return all(self.classify_host(host) == "block" for host in AMAZON_PROBE_HOSTS)

    def grok_would_be_allowed(self) -> bool:
        return all(self.classify_host(host) == "allow" for host in XAI_PROBE_HOSTS)


BADGE_LOCAL_ONLY = "LOCAL ONLY"
BADGE_OFFLINE_MESH = "OFFLINE MESH"
BADGE_SUBTITLE_LOCAL = "Cloud-Disconnected Mode"
BADGE_SUBTITLE_MESH = "Local-Only Mode"


def privacy_badge_label(*, amazon_blocked: bool, offline_mesh: bool) -> str | None:
    """Single live badge for the 480x480 face and Settings."""
    if offline_mesh:
        return BADGE_OFFLINE_MESH
    if amazon_blocked:
        return BADGE_LOCAL_ONLY
    return None


def privacy_badge_subtitle(badge: str | None) -> str | None:
    if badge == BADGE_OFFLINE_MESH:
        return BADGE_SUBTITLE_MESH
    if badge == BADGE_LOCAL_ONLY:
        return BADGE_SUBTITLE_LOCAL
    return None


def nft_table_present(*, runner: Any | None = None) -> bool:
    nft = shutil.which("nft")
    if not nft and runner is None:
        return False
    run = runner or subprocess.run
    try:
        result = run(
            ["nft", "list", "table", NFT_FAMILY, NFT_TABLE],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except Exception:
        return False
    return int(getattr(result, "returncode", 1) or 1) == 0


def script_path() -> Path | None:
    bundled = _repo_firewall_dir()
    if bundled:
        helper = bundled / "grok-spot-firewall.sh"
        if helper.is_file():
            return helper
    return None


@dataclass
class FirewallStatus:
    enabled: bool
    mode: str
    amazon_blocked: bool
    grok_allowed: bool
    applied: bool
    nft_available: bool
    badge: str | None
    dry_run: bool
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "amazon_blocked": self.amazon_blocked,
            "local_only": self.amazon_blocked,
            "grok_allowed": self.grok_allowed,
            "applied": self.applied,
            "nft_available": self.nft_available,
            "badge": self.badge,
            "badge_subtitle": privacy_badge_subtitle(self.badge),
            "dry_run": self.dry_run,
            "table": f"{NFT_FAMILY} {NFT_TABLE}",
            **self.extra,
        }


class FirewallEngine:
    def __init__(self, policy: FirewallPolicy | None = None, *, offline_mesh: bool = False):
        self.policy = policy or FirewallPolicy()
        self.offline_mesh = offline_mesh

    def status(self, *, runner: Any | None = None) -> FirewallStatus:
        applied = nft_table_present(runner=runner)
        amazon = self.policy.amazon_would_be_blocked()
        grok = self.policy.grok_would_be_allowed()
        dry_run = self.policy.mode != "enforce"
        badge = privacy_badge_label(amazon_blocked=amazon, offline_mesh=self.offline_mesh)
        return FirewallStatus(
            enabled=self.policy.enabled,
            mode=self.policy.mode,
            amazon_blocked=amazon,
            grok_allowed=grok,
            applied=applied,
            nft_available=bool(shutil.which("nft")),
            badge=badge,
            dry_run=dry_run,
            extra={
                "allow_hosts": list(self.policy.allow_hosts),
                "block_suffixes": list(self.policy.block_suffixes),
                "script": str(script_path() or ""),
            },
        )

    def plan(self) -> list[str]:
        lines = [
            f"add table {NFT_FAMILY} {NFT_TABLE}",
            f"add chain {NFT_FAMILY} {NFT_TABLE} outbound {{ type filter hook output priority 0; policy accept; }}",
            f"add chain {NFT_FAMILY} {NFT_TABLE} inbound {{ type filter hook input priority 0; policy accept; }}",
            f"add rule {NFT_FAMILY} {NFT_TABLE} outbound ct state established,related accept",
            f"add rule {NFT_FAMILY} {NFT_TABLE} inbound ct state established,related accept",
            f"add rule {NFT_FAMILY} {NFT_TABLE} outbound oif lo accept",
            f"add rule {NFT_FAMILY} {NFT_TABLE} inbound iif lo accept",
        ]
        lan_cidrs = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        for cidr in lan_cidrs:
            lines.append(
                f"add rule {NFT_FAMILY} {NFT_TABLE} inbound ip saddr {cidr} tcp dport {{ 8742, 8743 }} accept"
            )
        for cidr in self.policy.allow_cidrs:
            if ":" in cidr:
                lines.append(f"add rule {NFT_FAMILY} {NFT_TABLE} outbound ip6 daddr {cidr} accept")
            else:
                lines.append(f"add rule {NFT_FAMILY} {NFT_TABLE} outbound ip daddr {cidr} accept")
        for host in self.policy.allow_hosts:
            lines.append(f"# allow {host}")
        for host in self.policy.block_hosts:
            lines.append(f"# block {host}")
        for suffix in self.policy.block_suffixes:
            lines.append(f"# block suffix {suffix}")
        lines.append(f"# isolated table {NFT_FAMILY} {NFT_TABLE}; --flush deletes only this table")
        return lines

    def dry_run_script(self) -> str:
        helper = script_path()
        if helper is None:
            return "\n".join(self.plan())
        env = os.environ.copy()
        try:
            result = subprocess.run(
                ["sh", str(helper), "--dry-run"],
                capture_output=True,
                text=True,
                timeout=20,
                env=env,
            )
        except Exception as exc:  # noqa: BLE001
            return f"# firewall script failed: {exc}\n" + "\n".join(self.plan())
        text = (result.stdout or "") + (result.stderr or "")
        return text.strip() or "\n".join(self.plan())


def local_ipv4() -> str | None:
    from grok_spot.netstatus import lan_status

    status = lan_status()
    return status.ipv4


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="grok-spot-firewall", description="Grok Spot outbound firewall policy (dry-run default).")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--classify", metavar="HOST")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    engine = FirewallEngine()
    if args.classify:
        verdict = engine.policy.classify_host(args.classify)
        print(verdict)
        return 0 if verdict != "unknown" else 2
    if args.plan:
        print(engine.dry_run_script())
        return 0
    status = engine.status()
    if args.json or args.status or True:
        payload = status.as_dict()
        if args.json:
            json.dump(payload, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            print(
                f"badge={payload['badge'] or 'none'} "
                f"local_only={payload.get('local_only')} "
                f"grok_allowed={payload['grok_allowed']} "
                f"applied={payload['applied']} mode={payload['mode']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
