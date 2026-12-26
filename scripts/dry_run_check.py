#!/usr/bin/env python3
"""Package dry-run: installer, splash, settings hitboxes, companion, no secrets."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grok_spot.firewall import FirewallEngine, FirewallPolicy  # noqa: E402
from grok_spot.installer.plan import InstallAnswers, dry_run  # noqa: E402
from grok_spot.pqe import UnconfiguredProvider, build_provider  # noqa: E402
from grok_spot.splash import render_splash_bgra  # noqa: E402
from grok_spot.spot_settings import MAIN_HITS, hit_test  # noqa: E402
from grok_spot.webui import static_bytes  # noqa: E402


def main() -> int:
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="grok-spot-dry-") as tmp:
        plan = dry_run(
            InstallAnswers(wifi_ssid="demo", wifi_psk="demo", api_key="sk-demo-not-real"),
            work_dir=Path(tmp) / "work",
        )
        print(json.dumps({"work_dir": plan.work_dir, "steps": [s["id"] for s in plan.steps]}, indent=2))
        secrets = Path(plan.secrets_path).read_text(encoding="utf-8")
        if "sk-demo-not-real" not in secrets:
            errors.append("secrets.env missing api key")
        # Secrets must not land in the git checkout.
        if str(ROOT) in plan.work_dir and "tmp" not in plan.work_dir:
            errors.append("work dir resolved inside the repo")

    bgra = render_splash_bgra()
    if len(bgra) != 480 * 480 * 4:
        errors.append(f"splash size {len(bgra)}")

    if hit_test("main", 100, 150) != "vol_down":
        errors.append("vol_down hitbox drifted")
    if hit_test("main", 240, 400) != "back":
        errors.append("back hitbox drifted")
    if set(MAIN_HITS) < {"vol_down", "vol_up", "mute", "persona", "voice", "language", "back"}:
        errors.append("live Settings actions missing")

    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for token in ("*.img", "secrets.env", "wpa_supplicant.conf", "amonet-rook/"):
        if token not in gitignore:
            errors.append(f".gitignore missing {token}")

    policy = FirewallPolicy.from_config({"enabled": True, "mode": "dry-run"})
    if not policy.amazon_would_be_blocked():
        errors.append("amazon hosts not blocked by default policy")
    if not policy.grok_would_be_allowed():
        errors.append("xAI/Grok hosts not allowed by default policy")
    plan = "\n".join(FirewallEngine(policy).plan())
    if "inet grok_spot" not in plan:
        errors.append("firewall plan missing isolated table")
    if "8742" not in plan or "8743" not in plan:
        errors.append("firewall plan missing LAN companion ports 8742/8743")
    if "192.168.0.0/16" not in plan:
        errors.append("firewall plan missing RFC1918 LAN allow")

    index = static_bytes("index.html")
    if not index or b"GROK SPOT" not in index[0]:
        errors.append("webui index missing")
    if b"webpack" in (index[0] if index else b""):
        errors.append("webui must stay vanilla JS")
    if b"AMAZON BLOCKED" in (index[0] if index else b""):
        errors.append("webui must not show AMAZON BLOCKED")
    if b"LOCAL ONLY" not in (index[0] if index else b""):
        errors.append("webui missing LOCAL ONLY badge")

    rc_local = (ROOT / "hardware" / "echo-spot" / "rc.local").read_text(encoding="utf-8")
    if "chroot" not in rc_local or "/data/alpine-grok" not in rc_local:
        errors.append("rc.local splash must run via chroot python3")

    pqe = build_provider({})
    if not isinstance(pqe, UnconfiguredProvider):
        errors.append("default PQE provider must be unconfigured")

    helper = ROOT / "os" / "firewall" / "grok-spot-firewall.sh"
    if not helper.is_file():
        errors.append("os/firewall/grok-spot-firewall.sh missing")
    else:
        text = helper.read_text(encoding="utf-8")
        if "--apply" not in text or "dry-run" not in text:
            errors.append("firewall script missing dry-run/--apply")
        if "flush table inet filter" in text:
            errors.append("firewall script must not flush the global filter table")

    if errors:
        print("DRY-RUN FAILURES:", file=sys.stderr)
        for item in errors:
            print(f" - {item}", file=sys.stderr)
        return 1
    print("dry-run check OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
