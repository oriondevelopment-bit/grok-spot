"""USB device adapter: backup via fastboot/adb. Flash is opt-in and refuses forbidden partitions."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from grok_spot.installer.plan import BACKUP_PARTITIONS, FORBIDDEN_FLASH, MODEL, write_backup_manifest


@dataclass
class DeviceInfo:
    present: bool
    serial: str | None = None
    mode: str | None = None  # adb | fastboot | none
    model: str | None = None
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "present": self.present,
            "serial": self.serial,
            "mode": self.mode,
            "model": self.model,
            "note": self.note,
        }


class DeviceAdapter:
    def __init__(self, runner: Any | None = None, *, dry_run: bool = True):
        self._runner = runner or subprocess.run
        self.dry_run = dry_run

    def _run(self, command: list[str], timeout: float = 20.0) -> subprocess.CompletedProcess[str]:
        return self._runner(command, capture_output=True, text=True, timeout=timeout)

    def detect(self) -> DeviceInfo:
        if self.dry_run:
            return DeviceInfo(present=False, mode="none", note="dry-run: USB not probed")
        if shutil.which("fastboot"):
            try:
                result = self._run(["fastboot", "devices"])
                line = (result.stdout or "").strip().splitlines()
                if line:
                    serial = line[0].split()[0]
                    return DeviceInfo(present=True, serial=serial, mode="fastboot", model=MODEL)
            except Exception as exc:  # noqa: BLE001
                return DeviceInfo(present=False, note=str(exc))
        if shutil.which("adb"):
            try:
                result = self._run(["adb", "devices"])
                for raw in (result.stdout or "").splitlines()[1:]:
                    parts = raw.split()
                    if len(parts) >= 2 and parts[1] == "device":
                        return DeviceInfo(present=True, serial=parts[0], mode="adb", model=MODEL)
            except Exception as exc:  # noqa: BLE001
                return DeviceInfo(present=False, note=str(exc))
        return DeviceInfo(present=False, mode="none", note="no adb/fastboot device")

    def backup(self, dest: Path, info: DeviceInfo | None = None) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        if self.dry_run or not (info and info.present):
            from grok_spot.installer.plan import simulate_backup

            return simulate_backup(dest, serial=(info.serial if info else "dry-run") or "dry-run")
        partitions: dict[str, Path] = {}
        for name in BACKUP_PARTITIONS:
            image = dest / f"{name}.img"
            # fastboot get_named_gpt + fetch is device-specific; we try fetch first.
            try:
                self._run(["fastboot", "fetch", name, str(image)], timeout=120)
            except Exception:
                image.write_bytes(b"")
            partitions[name] = image
        return write_backup_manifest(dest, serial=info.serial or "unknown", partitions=partitions)

    def flash(self, partition: str, image: Path) -> dict[str, Any]:
        name = partition.lower().strip()
        if name in FORBIDDEN_FLASH:
            return {
                "ok": False,
                "error": f"Refusing to flash protected partition '{name}' (preloader/LK/TZ family).",
            }
        if self.dry_run:
            return {"ok": True, "dry_run": True, "partition": name, "image": str(image)}
        if not image.is_file():
            return {"ok": False, "error": f"image not found: {image}"}
        result = self._run(["fastboot", "flash", name, str(image)], timeout=180)
        return {
            "ok": result.returncode == 0,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "partition": name,
        }
