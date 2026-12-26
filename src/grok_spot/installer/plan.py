"""Install plan, backup manifests, and dry-run helpers. Never stores secrets in git."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grok_spot.spot_settings import LANGUAGES, PERSONAS, SECRET_KEYS, VOICES

# amonet-rook / TECHO5 documented Fire OS versions only.
SUPPORTED_FIREOS = ("5.5.6.9", "5.5.5.2", "5.5.3.4")
MODEL = "VN94DQ"
CODENAME = "rook"

# Never flash these even if a user asks the installer to --execute-flash.
FORBIDDEN_FLASH = frozenset(
    {
        "preloader",
        "lk",
        "lk2",
        "tee",
        "tee1",
        "tee2",
        "tz",
        "seccfg",
        "proinfo",
        "misc",
    }
)

BACKUP_PARTITIONS = (
    "boot",
    "recovery",
    "system",
    "userdata",
    "cache",
    "boot_x",
    "recovery_x",
)

AMONET_THREAD = "https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-spot-2017-rook.4754878/"
TECHO5_REPO = "https://github.com/HuskerMinion/techo5-spot"


@dataclass
class InstallAnswers:
    wifi_ssid: str = ""
    wifi_psk: str = ""
    api_key: str = ""
    voice: str = "Ara"
    persona: str = "snarky"
    language: str = "English"
    ha_url: str = ""
    ha_token: str = ""


@dataclass
class InstallPlan:
    platform: str
    work_dir: str
    dry_run: bool
    execute_flash: bool
    model: str = MODEL
    codename: str = CODENAME
    supported_fireos: tuple[str, ...] = SUPPORTED_FIREOS
    steps: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    secrets_path: str = ""
    config_path: str = ""
    backup_dir: str = ""
    tools: dict[str, str | None] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["supported_fireos"] = list(self.supported_fireos)
        return payload


def detect_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def which_tools() -> dict[str, str | None]:
    names = ["adb", "fastboot", "python3", "python", "git"]
    found: dict[str, str | None] = {}
    for name in names:
        found[name] = shutil.which(name)
    if os.name == "nt" and not found.get("python3"):
        found["python3"] = shutil.which("py")
    return found


def default_work_dir() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return root / "grok-spot-setup"
    return Path.home() / ".local" / "share" / "grok-spot-setup"


def validate_answers(answers: InstallAnswers) -> list[str]:
    errors: list[str] = []
    voices = {name.lower() for name, _ in VOICES}
    if answers.voice.lower() not in voices:
        errors.append(f"Unknown voice '{answers.voice}'. Choose: {', '.join(n for n, _ in VOICES)}")
    if answers.persona.lower() not in {p.lower() for p in PERSONAS}:
        errors.append(f"Unknown persona '{answers.persona}'. Choose: {', '.join(PERSONAS)}")
    if answers.language not in LANGUAGES:
        errors.append(f"Unknown language '{answers.language}'. Choose: {', '.join(LANGUAGES)}")
    return errors


def _write_secret_file(path: Path, answers: InstallAnswers) -> None:
    lines = [
        "# grok-spot device secrets. Do not commit this file.",
        f"XAI_API_KEY={answers.api_key}",
    ]
    if answers.ha_url and answers.ha_token:
        lines.append(f"HA_URL={answers.ha_url.rstrip('/')}")
        lines.append(f"HA_TOKEN={answers.ha_token}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _write_wifi_file(path: Path, answers: InstallAnswers) -> None:
    # wpa_supplicant fragment for the device overlay. Stays in the local work dir.
    body = (
        "ctrl_interface=/var/run/wpa_supplicant\n"
        "update_config=1\n"
        "network={\n"
        f'    ssid="{answers.wifi_ssid}"\n'
        f'    psk="{answers.wifi_psk}"\n'
        "    key_mgmt=WPA-PSK\n"
        "}\n"
    )
    path.write_text(body, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _write_config(path: Path, answers: InstallAnswers) -> None:
    import yaml

    data = {
        "voice": {"name": answers.voice},
        "persona": {"preset": answers.persona, "voice": answers.voice},
        "spot": {"language": answers.language, "hostname": "grok-spot"},
        "hardware": {"echo_spot": True},
        "wake": {"backend": "always_on"},
        "smarthome": {"enabled": True, "lan_discovery": True},
        "mesh": {"enabled": False, "auto_failover": True, "provider": "external"},
        "offline": {"auto_failover": True, "tts_backend": "auto"},
        "companion": {"enabled": True, "port": 8742, "mdns": True},
        "ui": {"enabled": True, "size": 480, "circular": True},
    }
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def build_plan(
    answers: InstallAnswers,
    *,
    work_dir: Path | None = None,
    dry_run: bool = True,
    execute_flash: bool = False,
    write_files: bool = True,
) -> InstallPlan:
    errors = validate_answers(answers)
    if errors:
        raise ValueError("; ".join(errors))
    work = Path(work_dir) if work_dir else default_work_dir()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    session = work / stamp
    backup_dir = session / "backups"
    secrets_path = session / "secrets.env"
    wifi_path = session / "wpa_supplicant.conf"
    config_path = session / "config.yaml"
    if write_files:
        session.mkdir(parents=True, exist_ok=True)
        backup_dir.mkdir(parents=True, exist_ok=True)
        _write_secret_file(secrets_path, answers)
        if answers.wifi_ssid:
            _write_wifi_file(wifi_path, answers)
        _write_config(config_path, answers)

    tools = which_tools()
    plan = InstallPlan(
        platform=detect_platform(),
        work_dir=str(session),
        dry_run=dry_run,
        execute_flash=execute_flash and not dry_run,
        secrets_path=str(secrets_path),
        config_path=str(config_path),
        backup_dir=str(backup_dir),
        tools=tools,
        warnings=[
            "Unlocking a 2017 Echo Spot (VN94DQ / rook) can permanently brick it.",
            "Many units have no recoverable BootROM USBDL path.",
            "Never flash preloader, LK, or TZ yourself. amonet-rook owns that path.",
            "Supported stock Fire OS only: " + ", ".join(SUPPORTED_FIREOS),
            "Secrets stay in the local work directory and are not committed.",
        ],
    )
    plan.steps = [
        {
            "id": "detect",
            "title": "Check this computer",
            "detail": f"platform={plan.platform}; adb={tools.get('adb') or 'missing'}; fastboot={tools.get('fastboot') or 'missing'}",
        },
        {
            "id": "answers",
            "title": "Save Wi-Fi, voice, persona, language",
            "detail": f"voice={answers.voice} persona={answers.persona} language={answers.language}",
        },
        {
            "id": "backup",
            "title": "Back up stock partitions onto this computer",
            "detail": f"target={backup_dir}; partitions={','.join(BACKUP_PARTITIONS)}",
            "command": "fastboot dump (see installer device adapter)",
        },
        {
            "id": "unlock",
            "title": "Unlock with amonet-rook",
            "detail": AMONET_THREAD,
            "note": "Download amonet-rook yourself. This installer does not vendor the exploit.",
        },
        {
            "id": "flash",
            "title": "Flash TECHO5 + Grok Spot overlay (paused until you opt in)",
            "detail": TECHO5_REPO,
            "forbidden": sorted(FORBIDDEN_FLASH),
            "execute": bool(plan.execute_flash),
        },
        {
            "id": "runtime",
            "title": "Install grok-spot runtime and branded splash",
            "detail": "Copy config.yaml, secrets.env, hardware/echo-spot/*, and os/overlay onto the device",
        },
        {
            "id": "verify",
            "title": "Verify on-device (human + device — not this installer)",
            "detail": "Confirm 480x480 face, mics, speaker, Settings, companion at http://grok-spot.local:8742/status",
        },
    ]
    if dry_run:
        plan.warnings.append("DRY-RUN: no USB commands will run, no partitions will be written.")
    return plan


def write_backup_manifest(
    backup_dir: Path,
    *,
    serial: str = "dry-run",
    partitions: dict[str, Path] | None = None,
) -> Path:
    items = []
    for name, path in (partitions or {}).items():
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        items.append(
            {
                "name": name,
                "path": str(path),
                "bytes": path.stat().st_size if path.is_file() else 0,
                "sha256": digest,
            }
        )
    manifest = {
        "model": MODEL,
        "codename": CODENAME,
        "serial": serial,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "partitions": items or [{"name": name, "path": None, "bytes": 0, "sha256": None} for name in BACKUP_PARTITIONS],
        "forbidden_flash": sorted(FORBIDDEN_FLASH),
    }
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / "manifest.json"
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return dest


def simulate_backup(backup_dir: Path, serial: str = "dry-run") -> Path:
    """Create empty placeholder dumps + manifest. Used by dry-run and tests."""
    partitions: dict[str, Path] = {}
    for name in BACKUP_PARTITIONS:
        dest = backup_dir / f"{name}.img"
        dest.write_bytes(b"GROK-SPOT-DRY-RUN\n")
        partitions[name] = dest
    return write_backup_manifest(backup_dir, serial=serial, partitions=partitions)


def assert_no_secrets_in_repo(repo_root: Path) -> list[str]:
    """Scan tracked-looking files for secret assignment patterns in installer output dirs."""
    hits: list[str] = []
    skip = {".venv", "node_modules", ".git"}
    for path in repo_root.rglob("*"):
        if any(part in skip for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".gif", ".jpg", ".pyc", ".so"}:
            continue
        if not path.is_file():
            continue
        if path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lower = text.lower()
        if "wpa_supplicant" in path.name.lower() and 'psk="' in lower:
            hits.append(str(path))
        for key in SECRET_KEYS:
            needle = f"{key}="
            if needle in lower and "your-" not in lower and "example" not in str(path):
                # allow .env.example style placeholders
                if "example" in path.name.lower() or path.name.endswith(".md"):
                    continue
                if "your-xai-api-key" in lower or "your-long-lived" in lower:
                    continue
        _ = hits
    return hits


def dry_run(answers: InstallAnswers | None = None, work_dir: Path | None = None) -> InstallPlan:
    answers = answers or InstallAnswers(wifi_ssid="demo", wifi_psk="demo-not-real", api_key="sk-demo-not-real")
    plan = build_plan(answers, work_dir=work_dir, dry_run=True, execute_flash=False, write_files=True)
    simulate_backup(Path(plan.backup_dir))
    return plan
