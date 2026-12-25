# Echo Spot 1st Gen (`VN94DQ` / `rook`) Hardware Runtime

Verified live on Amazon Echo Spot 1st Gen (`VN94DQ`, MediaTek MT8163V `aarch64`, 480x480 round framebuffer) running Alpine Linux (`TECHO5` base) with an isolated Alpine 3.21 chroot at `/data/alpine-grok`.

## Included files

- `run_spot.py` — Echo Spot hardware runner:
  - **4-Mic Array (`hw:0,22`, `TLV320AIC3101 Capture`)**: 6-channel `S24_3LE` at 16 kHz (`RW_INTERLEAVED` via `arecord`), averaging channels 0–3 and resampling to 24 kHz mono for xAI Grok Voice 3.0 Realtime.
  - **Speaker (`hw:0,23`, `TLV320AIC3204 Playback`)**: 48 kHz stereo `S16_LE` via `aplay` with `hw:0,1` (`pcmC0D1c`) held open for the MediaTek DL1 DRAM clock, plus automatic `aplay` respawn.
  - **480x480 Round Framebuffer (`/dev/fb0`)**: 32-bit `BGRA` animated Grok Bot face, live captions, and clock.
  - **Physical Top Buttons**: 64-bit `input_event` (`<qqHHi`, 24 bytes) reader on `/dev/input/event4` (`KEY_VOLUMEDOWN=114`, `KEY_VOLUMEUP=115`) and `/dev/input/event0` (`KEY_POWER=116` software mute).
  - **Touchscreen Settings Overlay (`/dev/input/event5`, `mtk-tpd`)**: Tap anywhere on the face to adjust volume, toggle mic mute, switch personas (`snarky`, `helpful`, `jarvis`, `concise`, `pirate`), switch Grok voices (`Ara`, `Rex`, `Eve`, `Leo`, `Sal`), and switch languages with instant session reload and YAML persistence.
- `unmute_spot.sh` — ALSA mixer initialization for both the `TLV320AIC3204` speaker and the dual `TLV320AIC3101` 4-mic ADCs (`ADC_A`/`ADC_B` `DIF1_L/R` routing and `MICPGA=40,40`).
- `rc.local` — Boot autostart hook that holds stock UI, keeps `/sbin/watchdog` alive, initializes ALSA, bind-mounts `/dev`, `/proc`, `/sys`, and `/data/grok-spot` into `/data/alpine-grok`, and launches `run_spot.py`.

## Roadmap

- Branded open-source OS image (replacing TECHO5 boot splash)
- Guided one-click desktop installer (backup, unlock, flash, Wi-Fi & API key setup)
- Smart home / IoT integration (Home Assistant + local LAN / MQTT / Matter)
- Offline / grid-down auto-switch to NOIC Mesh Node & Repeater with local offline TTS
