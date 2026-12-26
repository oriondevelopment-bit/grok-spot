#!/usr/bin/env python3
"""Package dry-run: installer, splash, settings hitboxes, companion, no secrets."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grok_spot.installer.plan import InstallAnswers, dry_run  # noqa: E402
from grok_spot.splash import render_splash_bgra  # noqa: E402
from grok_spot.spot_settings import MAIN_HITS, hit_test  # noqa: E402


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

    if errors:
        print("DRY-RUN FAILURES:", file=sys.stderr)
        for item in errors:
            print(f" - {item}", file=sys.stderr)
        return 1
    print("dry-run check OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
