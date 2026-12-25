"""Hardware button / mute hook interface, including Echo Spot sysfs mute."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

logger = logging.getLogger("grok_spot.hardware")


class HardwareHooks(Protocol):
    def is_muted(self) -> bool: ...
    def poll_wake(self) -> bool: ...
    def close(self) -> None: ...


class NullHardware:
    def is_muted(self) -> bool:
        return False

    def poll_wake(self) -> bool:
        return False

    def close(self) -> None:
        return None


class EchoSpotHardware:
    """Best-effort hooks for a rooted Echo Spot 1st gen (rook).

    Mute state is read from the MediaTek privacy sysfs node used by Fire OS.
    Action / mute button wake can be extended by a board-specific input reader.
    """

    def __init__(self, mute_sysfs: str = "/sys/devices/soc/10010000.keypad/privacy_state"):
        self.mute_path = Path(mute_sysfs)
        self._last_wake = False

    def is_muted(self) -> bool:
        try:
            raw = self.mute_path.read_text(encoding="utf-8").strip().lower()
        except OSError:
            return False
        return raw in {"1", "on", "muted", "true", "privacy"}

    def poll_wake(self) -> bool:
        return False

    def close(self) -> None:
        return None


def build_hardware(echo_spot: bool, mute_sysfs: str) -> HardwareHooks:
    if echo_spot:
        logger.info("Echo Spot hardware hooks enabled (%s)", mute_sysfs)
        return EchoSpotHardware(mute_sysfs)
    return NullHardware()
