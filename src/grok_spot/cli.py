"""Command-line interface for grok-spot."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from grok_spot import __version__
from grok_spot.audio import list_devices
from grok_spot.config import load_config
from grok_spot.daemon import GrokSpotDaemon
from grok_spot.persona import list_personas


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-spot",
        description="Direct Grok Voice 3.0 Realtime home assistant daemon for Echo Spot and desktop.",
    )
    parser.add_argument("--config", help="Path to config.yaml")
    parser.add_argument("--ptt", action="store_true", help="Push-to-talk / keyboard wake (Space or Enter)")
    parser.add_argument("--headless", action="store_true", help="Run without the 480x480 display UI")
    parser.add_argument(
        "--wake",
        choices=["keyboard", "openwakeword", "always_on"],
        help="Wake backend override",
    )
    parser.add_argument("--always-on", action="store_true", help="Skip wake word and keep sessions ready")
    parser.add_argument("--persona", help="Persona preset: snarky, jarvis, friendly, helpful, concise, pirate")
    parser.add_argument("--voice", help="Voice override: Ara, Rex, Sal, Eve, Leo")
    parser.add_argument("--list-devices", action="store_true", help="List audio input/output devices and exit")
    parser.add_argument("--list-personas", action="store_true", help="List persona presets and exit")
    parser.add_argument(
        "--demo-ui",
        action="store_true",
        help="Preview the animated Grok Bot face cycling through UI states (no API key required)",
    )
    parser.add_argument(
        "--demo-settings",
        action="store_true",
        help="Preview the 480x480 Settings overlay (voice, persona, IoT, mesh, usage ring)",
    )
    parser.add_argument(
        "--demo-usage",
        action="store_true",
        help="Preview the Usage & Reset countdown ring",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Run the guided installer (same as grok-spot-setup)",
    )
    parser.add_argument(
        "--firewall-status",
        action="store_true",
        help="Print outbound firewall / AMAZON BLOCKED policy status (dry-run, non-destructive)",
    )
    parser.add_argument("--version", action="version", version=f"grok-spot {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_personas:
        for name in list_personas():
            print(name)
        return 0

    if args.list_devices:
        try:
            print(json.dumps(list_devices(), indent=2))
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"Unable to list audio devices: {exc}", file=sys.stderr)
            return 1

    if args.demo_ui:
        from grok_spot.ui import run_demo_ui

        return run_demo_ui()

    if args.demo_settings:
        from grok_spot.ui import run_settings_demo

        return run_settings_demo()

    if args.demo_usage:
        from grok_spot.ui import run_usage_demo

        return run_usage_demo()

    if args.setup:
        from grok_spot.installer.cli import main as setup_main

        return setup_main([])

    if args.firewall_status:
        from grok_spot.firewall import main as firewall_main

        return firewall_main(["--status"])

    wake_backend = args.wake
    if args.always_on:
        wake_backend = "always_on"
    elif args.ptt and not wake_backend:
        wake_backend = "keyboard"

    config = load_config(
        args.config,
        overrides={
            "headless": args.headless,
            "ptt": args.ptt or args.wake == "keyboard",
            "wake_backend": wake_backend,
            "persona": args.persona,
            "voice": args.voice,
        },
    )
    daemon = GrokSpotDaemon(config)
    try:
        asyncio.run(daemon.run())
    except KeyboardInterrupt:
        daemon.request_stop()
    return 0
