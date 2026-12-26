# Grok Spot / NOIC branded OS overlay

This is **not** a from-scratch Linux distribution. The verified live device runs
[TECHO5 Spot](https://github.com/HuskerMinion/techo5-spot) (Alpine) with grok-spot
in `/data/alpine-grok`. These files replace the TECHO5 boot splash and hostname
with Grok Spot / NOIC Survival branding **after** TECHO5 is already on the unit.

Do not flash from a cloud agent. Copy this overlay onto a device only after you
have a working TECHO5 image and a partition backup.

## What is in this folder

| Path | Purpose |
| --- | --- |
| `overlay/etc/hostname` | `grok-spot` so mDNS can be `grok-spot.local` |
| `overlay/etc/motd` | Login banner |
| `overlay/etc/avahi/services/grok-spot.service` | Advertise companion HTTP |
| `firewall/` | Local-Only outbound allowlist (dry-run default, isolated `inet grok_spot` table, LAN 8742/8743) |
| `overlay/etc/local.d/grok-spot-splash.start` | Draw the branded splash on `/dev/fb0` |
| `branding/` | Notes + generator wrapper |

The splash itself is `chroot /data/alpine-grok /usr/bin/python3 -m grok_spot.splash --fb /dev/fb0`
(stdlib renderer). The TECHO5 **host** Alpine image does not ship `python3`; it
lives in the `/data/alpine-grok` chroot. Host `python3` is only a fallback.

## Apply on a running TECHO5 image (human + device)

```sh
# From a checkout of this repo, with the Spot on the LAN over SSH/adb:
rsync -a os/overlay/ root@<spot>:/
# Splash runs via chroot python3 on the live unit:
rsync -a src/grok_spot/splash.py root@<spot>:/data/grok-spot/splash.py
```

`hardware/echo-spot/rc.local` already holds the TECHO5 UI (`touch /run/techo5/hold`)
and now draws the Grok Spot splash before launching `run_spot.py`. That is the
live boot path; keep it if the chroot runner is what you use today.

## Building a redistributable image

1. Unlock with amonet-rook (see `docs/SETUP.md`).
2. Install TECHO5 Spot v1.4.88 or newer.
3. Overlay these files.
4. Copy `hardware/echo-spot/{run_spot.py,unmute_spot.sh,rc.local}` as on the live unit.
5. Do **not** bake `XAI_API_KEY`, Wi-Fi PSKs, or partition dumps into the image.

A full `.img` is not produced in CI: the device is aarch64 MediaTek and flashing
it is a brick risk. `grok-spot-setup --dry-run` generates the overlay artifacts
locally instead.
