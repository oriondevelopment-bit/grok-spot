# Completeness report

What this pull request contains vs what still needs a physical Echo Spot or
Craig’s go-ahead before any flash.

## Complete in this repository

| Item | Status |
| --- | --- |
| 1. Branded OS overlay + stdlib 480×480 splash (Grok Spot / NOIC) | **Implemented.** Overlay under `os/`, splash module, `rc.local` hook. Does not produce a flashable `.img` in CI. |
| 2. Guided installer Mac/Linux/Windows | **Implemented.** `grok-spot-setup` / `installer/setup.sh` / `setup.ps1`. Dry-run by default. Backs up to a local work dir. Prints amonet-rook + TECHO5 steps. Refuses preloader/LK/TZ. Does not vendor the exploit. Never commits secrets. |
| 3. In-device Settings | **Implemented.** Live page-main hitboxes unchanged (volume, mute, persona, voice, language, BACK). Title tap opens IoT / mesh / F-M-N / usage / companion. Persist still writes `config.yaml`. Personas `helpful` / `concise` / `pirate` added so hardware cycling matches packaged YAML. |
| 4. Smart home | **Implemented.** HA (existing) + unified lights/plugs/thermostats/locks/sensors + MQTT extra + Matter-via-HA + SSDP LAN discovery. |
| 5. Offline failover | **Implemented.** Connectivity probe, auto-failover, manual MESH toggle, local TTS backends, **NOIC integration point** (HTTP / CLI / Python plugin). No invented mesh protocol. |
| 6. Companion Mode | **Implemented.** HTTP `/status` + events, WebSocket, desktop `grok-spot-watch`, wink + chime on complete, usage ring, ESP32-C3 scaffold. |
| Docs + tests + dry-run | **Implemented.** See `tests/test_package_*.py` and `scripts/dry_run_check.py`. |

## Scaffolded (honest)

- **NOIC Mesh Node & Repeater software** — not in this repo. Contract is in `docs/OFFLINE_MESH.md`.
- **Direct Matter commissioning** — use Home Assistant’s Matter hub.
- **Grok Spot Mini firmware** — compiles against placeholder pins; GC9A01 pinout must be confirmed on the real keychain PCB.
- **Redistributable TECHO5+Grok `.img`** — overlay + installer plan only; building the aarch64 image needs the device toolchain and Craig’s flash go-ahead.

## Needs the physical device (do not do from this agent)

- USB unlock, partition dump of a real unit, amonet-rook, TECHO5 flash
- Confirm ALSA `hw:0,22` / `hw:0,23` still match after overlay (live `run_spot.py` left intact)
- Confirm title-tap “more” page and wink on the 480×480 panel
- avahi / `grok-spot.local` on the TECHO5 image
- End-to-end MQTT / HA against Craig’s home LAN
- Any spend-affecting xAI session beyond local dry-run

## Live hardware behavior preserved

`SpotAudioIO` (4-mic `hw:0,22`, speaker `hw:0,23`, DL1 clock), `unmute_spot.sh`,
button codes, and **page-main Settings coordinates** are unchanged. Persona
cycling now reloads the prompt on APPLY (previously it only wrote YAML until
process restart) — required for Settings to match the documented behavior.
