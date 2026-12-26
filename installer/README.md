# Guided installer (Mac, Linux, Windows)

Non-expert path: you never have to memorize fastboot flags. The installer
**defaults to dry-run** and will not flash a Spot unless you opt in.

## 1. On this computer

**Mac / Linux**

```bash
git clone https://github.com/oriondevelopment-bit/grok-spot
cd grok-spot
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[ui,dev]"
sh installer/setup.sh
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/oriondevelopment-bit/grok-spot
cd grok-spot
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[ui,dev]"
powershell -File installer\setup.ps1
```

It will prompt for:

- Wi-Fi name and password
- xAI API key
- Voice (Ara female, Rex male, Eve female, Leo male, Sal neutral)
- Persona and language
- Optional Home Assistant URL + token

Those values are written under `~/.local/share/grok-spot-setup/<timestamp>/`
(Windows: `%LOCALAPPDATA%\grok-spot-setup\`). That folder is **not** in git.
`secrets.env` is chmod 600.

## 2. Backup, unlock, flash (your hardware, your risk)

Dry-run always simulates backups as tiny placeholder `.img` files plus a
`manifest.json`.

To talk to a real Spot you need [Android platform-tools](https://developer.android.com/tools/releases/platform-tools)
(`adb`, `fastboot`) and a USB cable. Then:

```bash
grok-spot-setup --no-dry-run
# type I-UNDERSTAND-BRICK-RISK when asked
```

Flash is a **second** opt-in (`--execute-flash --brick-ok`). The installer
refuses to flash `preloader`, `lk`, `tee`, or `tz`.

Unlock is **amonet-rook**. This repo does not vendor the exploit. Follow:

https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-spot-2017-rook.4754878/

Supported stock images only: Fire OS **5.5.6.9**, **5.5.5.2**, **5.5.3.4**.

Linux userspace: **[TECHO5 Spot](https://github.com/HuskerMinion/techo5-spot)**.
After that, apply `os/overlay` and copy `hardware/echo-spot/`.

## 3. Runtime on the Spot

On the live verified path the daemon is **not** systemd. It is:

- Alpine host + `/data/alpine-grok` chroot
- `hardware/echo-spot/rc.local` starts `run_spot.py`

See `docs/SETUP.md` and `hardware/echo-spot/README.md`.

## Secrets policy

Never commit:

- `XAI_API_KEY`, `HA_TOKEN`, MQTT passwords
- Wi-Fi PSKs / `wpa_supplicant.conf`
- Partition dumps (`*.img`, `backups/`)
- `amonet-rook/` if you cloned it beside this repo
