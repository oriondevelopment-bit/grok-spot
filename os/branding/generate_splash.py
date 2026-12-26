#!/usr/bin/env python3
"""Generate Grok Spot / NOIC boot splash PNG + raw BGRA into assets/splash/."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from grok_spot.splash import render_splash_bgra, save_png  # noqa: E402

DEST = ROOT / "assets" / "splash"


def main() -> int:
    DEST.mkdir(parents=True, exist_ok=True)
    save_png(DEST / "grok-spot-boot.png")
    (DEST / "grok-spot-boot.bgra").write_bytes(render_splash_bgra())
    print(f"wrote {DEST / 'grok-spot-boot.png'} and .bgra")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
