"""Interactive grok-spot-setup for Mac, Linux, and Windows."""

from __future__ import annotations

import argparse
import json
import os
import sys
from getpass import getpass
from pathlib import Path

from grok_spot.installer.device import DeviceAdapter
from grok_spot.installer.plan import (
    AMONET_THREAD,
    TECHO5_REPO,
    InstallAnswers,
    build_plan,
    detect_platform,
)
from grok_spot.spot_settings import LANGUAGES, PERSONAS, VOICES


INTRO = """
Grok Spot / NOIC Survival installer
===================================

This sets up a first-generation Amazon Echo Spot (2017, model VN94DQ,
codename rook) as a Grok voice assistant.

What happens:
  1. Check this computer (Mac, Linux, or Windows)
  2. Ask for Wi-Fi, xAI API key, voice, persona, and language
  3. Back up stock partitions onto THIS computer (never into git)
  4. Walk through amonet-rook unlock (you download that package)
  5. Flash TECHO5 + Grok Spot branding (only if you opt in)
  6. Install the grok-spot runtime

WARNING: Unlocking this device can permanently brick it.
This installer defaults to DRY-RUN and will not flash anything unless you
pass --execute-flash AND type I-UNDERSTAND-BRICK-RISK.

Read first:
  {amonet}
  {techo5}
""".format(amonet=AMONET_THREAD, techo5=TECHO5_REPO)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-spot-setup",
        description="Guided Grok Spot installer (backup, unlock, flash, runtime).",
    )
    parser.add_argument("--dry-run", action="store_true", default=True, help="Do not talk to USB (default)")
    parser.add_argument("--no-dry-run", action="store_true", help="Allow USB detect/backup if tools exist")
    parser.add_argument("--execute-flash", action="store_true", help="Actually flash (requires brick confirmation)")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--wifi-ssid", default="")
    parser.add_argument("--wifi-psk", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--api-key-from-env", action="store_true")
    parser.add_argument("--voice", default="Ara")
    parser.add_argument("--persona", default="snarky")
    parser.add_argument("--language", default="English")
    parser.add_argument("--ha-url", default="")
    parser.add_argument("--ha-token", default="")
    parser.add_argument("--json", action="store_true", help="Print the plan as JSON")
    parser.add_argument("--brick-ok", action="store_true", help="Same as typing I-UNDERSTAND-BRICK-RISK")
    return parser


def _prompt(label: str, default: str = "", *, secret: bool = False) -> str:
    hint = f" [{default}]" if default else ""
    if secret:
        value = getpass(f"{label}{hint}: ")
    else:
        value = input(f"{label}{hint}: ")
    return value.strip() or default


def collect_answers(args: argparse.Namespace) -> InstallAnswers:
    api_key = args.api_key
    if args.api_key_from_env:
        api_key = os.environ.get("XAI_API_KEY") or api_key
    answers = InstallAnswers(
        wifi_ssid=args.wifi_ssid,
        wifi_psk=args.wifi_psk,
        api_key=api_key,
        voice=args.voice,
        persona=args.persona,
        language=args.language,
        ha_url=args.ha_url,
        ha_token=args.ha_token,
    )
    if args.non_interactive:
        if not answers.api_key:
            answers.api_key = os.environ.get("XAI_API_KEY") or ""
        return answers
    print(INTRO)
    print(f"Detected OS: {detect_platform()}")
    print("Voices:", ", ".join(f"{n} ({t})" for n, t in VOICES))
    print("Personas:", ", ".join(PERSONAS))
    print("Languages:", ", ".join(LANGUAGES))
    print()
    answers.wifi_ssid = _prompt("Wi-Fi network name (SSID)", answers.wifi_ssid)
    answers.wifi_psk = _prompt("Wi-Fi password", answers.wifi_psk, secret=True)
    answers.api_key = _prompt("xAI API key (XAI_API_KEY)", answers.api_key, secret=True)
    answers.voice = _prompt("Voice (Ara/Rex/Eve/Leo/Sal)", answers.voice)
    answers.persona = _prompt("Persona", answers.persona)
    answers.language = _prompt("Language", answers.language)
    answers.ha_url = _prompt("Home Assistant URL (optional)", answers.ha_url)
    if answers.ha_url:
        answers.ha_token = _prompt("Home Assistant long-lived token", answers.ha_token, secret=True)
    return answers


def confirm_brick(args: argparse.Namespace) -> bool:
    if args.brick_ok:
        return True
    if args.non_interactive:
        return False
    print()
    print("Type I-UNDERSTAND-BRICK-RISK to allow USB backup (still no flash unless --execute-flash).")
    print("Press Enter to stay in dry-run.")
    value = input("> ").strip()
    return value == "I-UNDERSTAND-BRICK-RISK"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dry_run = not args.no_dry_run
    try:
        answers = collect_answers(args)
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 1
    if not answers.api_key and not dry_run:
        print("An xAI API key is required for a live install. Aborting.", file=sys.stderr)
        return 2
    if not dry_run and not confirm_brick(args):
        print("Staying in dry-run.")
        dry_run = True
        args.execute_flash = False
    if args.execute_flash and dry_run:
        print("--execute-flash ignored during dry-run.", file=sys.stderr)
        args.execute_flash = False
    if args.execute_flash and not args.brick_ok and args.non_interactive:
        print("Refusing --execute-flash in non-interactive mode without --brick-ok.", file=sys.stderr)
        return 3

    plan = build_plan(
        answers,
        work_dir=args.work_dir,
        dry_run=dry_run,
        execute_flash=bool(args.execute_flash),
        write_files=True,
    )
    adapter = DeviceAdapter(dry_run=dry_run)
    info = adapter.detect()
    backup_manifest = adapter.backup(Path(plan.backup_dir), info)

    if args.json:
        payload = plan.as_dict()
        payload["device"] = info.as_dict()
        payload["backup_manifest"] = str(backup_manifest)
        print(json.dumps(payload, indent=2))
        return 0

    print()
    print(f"Work directory: {plan.work_dir}")
    print(f"Config:         {plan.config_path}")
    print(f"Secrets:        {plan.secrets_path}  (mode 600, not in git)")
    print(f"Backup:         {backup_manifest}")
    print(f"Device:         {info.as_dict()}")
    print()
    for index, step in enumerate(plan.steps, 1):
        print(f"{index}. {step['title']}")
        print(f"   {step.get('detail')}")
        if step.get("note"):
            print(f"   {step['note']}")
    print()
    for warning in plan.warnings:
        print(f"! {warning}")
    print()
    print("Next: copy hardware/echo-spot/ onto the device after Linux is running,")
    print("      then sh deploy/install-spot.sh  (or keep the live chroot runner).")
    print("Companion will advertise http://grok-spot.local:8742/status")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
