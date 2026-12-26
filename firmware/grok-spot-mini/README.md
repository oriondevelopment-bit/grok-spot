# Grok Spot Mini (ESP32-C3 keychain)

Optional matching companion: a round-screen ESP32-C3 puck that mirrors Live Agent
Companion Mode from `http://grok-spot.local:8742`.

This is a **scaffold**. It compiles against PlatformIO + Arduino-ESP32 once you
copy `include/config.h.example` to `include/config.h` and fill in Wi-Fi. It does
**not** flash itself, and it does **not** contain secrets.

## Hardware (planned)

- ESP32-C3 SuperMini or similar
- 240×240 round GC9A01 SPI panel (common keychain / watch modules)
- Optional piezo on GPIO5 for the done-chime
- USB-C for power; no battery circuit is specified here

## What it does

1. Joins the same LAN as the Echo Spot.
2. Polls `GET /status` every second (HTTP is enough; WebSocket is TODO).
3. Draws a cyan usage-style ring + 3-line step text on the round panel.
4. On `wink: true` or a `done` step, blinks the ring and chirps the piezo.

## Build (when you have the board)

```bash
cp firmware/grok-spot-mini/include/config.h.example firmware/grok-spot-mini/include/config.h
# edit SSID / password / grok-spot host locally — never commit config.h
pio run -d firmware/grok-spot-mini
pio run -d firmware/grok-spot-mini -t upload
```

`config.h` is gitignored. The example file is the only checked-in template.

## Still needed (physical device)

- Confirm GC9A01 pinout on the specific keychain PCB
- Tune SPI clock for the cheap round panels
- Optional: WebSocket client instead of HTTP poll
- Enclosure / lanyard CAD (not in this repo yet)
