"""Shared Echo Spot Settings model, persistence, and 480x480 hit testing.

Page ``main`` hitboxes match the verified live ``hardware/echo-spot/run_spot.py``
overlay. Do not change those coordinates; the physical device is trained on them.
New IoT / mesh / usage / gender shortcuts live on page ``more`` (title tap).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PERSONAS = ["snarky", "helpful", "jarvis", "concise", "pirate"]
VOICES: list[tuple[str, str]] = [
    ("Ara", "F"),
    ("Rex", "M"),
    ("Eve", "F"),
    ("Leo", "M"),
    ("Sal", "N"),
]
LANGUAGES = [
    "English",
    "Spanish",
    "French",
    "German",
    "Italian",
    "Portuguese",
    "Japanese",
]
GENDER_VOICES = {
    "F": [name for name, tag in VOICES if tag == "F"],
    "M": [name for name, tag in VOICES if tag == "M"],
    "N": [name for name, tag in VOICES if tag == "N"],
}

# Live-device page-main hitboxes. Tests lock these numbers.
MAIN_HITS = {
    "vol_down": (68, 128, 166, 184),
    "vol_up": (314, 128, 412, 184),
    "mute": (66, 196, 232, 250),
    "persona": (246, 196, 414, 250),
    "voice": (66, 262, 232, 316),
    "language": (246, 262, 414, 316),
    "back": (0, 336, 479, 479),
    "more": (0, 0, 479, 119),
}

MORE_HITS = {
    "main": (0, 0, 479, 119),
    "ha": (66, 128, 232, 184),
    "mesh": (246, 128, 414, 184),
    "voice_f": (66, 196, 166, 250),
    "voice_m": (176, 196, 304, 250),
    "voice_n": (314, 196, 414, 250),
    "usage": (66, 262, 232, 316),
    "companion": (246, 262, 414, 316),
    "memory": (48, 336, 168, 398),
    "firewall": (312, 336, 432, 398),
    "back": (0, 336, 479, 479),
}

USAGE_HITS = {
    "back": (0, 0, 479, 479),
}

MEMORY_HITS = {
    "back": (0, 336, 479, 479),
}

FIREWALL_HITS = {
    "toggle": (66, 196, 414, 250),
    "back": (0, 336, 479, 479),
}

SECRET_KEYS = {
    "xai_api_key",
    "api_key",
    "ha_token",
    "mqtt_password",
    "wifi_psk",
    "wifi_password",
    "password",
    "token",
    "secret",
}


def _in_rect(x: int, y: int, rect: tuple[int, int, int, int]) -> bool:
    x0, y0, x1, y1 = rect
    return x0 <= x <= x1 and y0 <= y <= y1


def hit_test(page: str, x: int, y: int) -> str | None:
    """Return a settings action name for a tap, or None."""
    table = {
        "main": MAIN_HITS,
        "more": MORE_HITS,
        "usage": USAGE_HITS,
        "memory": MEMORY_HITS,
        "firewall": FIREWALL_HITS,
    }.get(page)
    if not table:
        return None
    # Check more-specific regions before the large BACK/MORE bands.
    ordered = [key for key in table if key not in {"back", "more", "main"}] + [
        key for key in table if key in {"back", "more", "main"}
    ]
    for action in ordered:
        if _in_rect(x, y, table[action]):
            return action
    return None


def voice_label(name: str) -> str:
    cur = str(name or "Ara").capitalize()
    for voice, tag in VOICES:
        if voice.lower() == cur.lower():
            return f"{voice} ({tag})"
    return cur


def next_in(sequence: list[str], current: str) -> str:
    try:
        return sequence[(sequence.index(current) + 1) % len(sequence)]
    except ValueError:
        return sequence[0]


def next_voice(current: str) -> str:
    names = [name for name, _ in VOICES]
    cur = str(current or "Ara").capitalize()
    if cur not in names:
        lowered = {name.lower(): name for name in names}
        cur = lowered.get(cur.lower(), names[0])
    return next_in(names, cur)


def voice_for_gender(gender: str, current: str | None = None) -> str:
    group = GENDER_VOICES.get(gender.upper()) or GENDER_VOICES["F"]
    if current:
        cur = str(current).capitalize()
        if cur in group:
            return next_in(group, cur)
    return group[0]


def pcm_to_percent(pcm: int, lo: int = 55, hi: int = 155) -> int:
    span = max(1, hi - lo)
    return int(round((max(lo, min(hi, pcm)) - lo) * 100 / span))


def percent_to_pcm(pct: int, lo: int = 55, hi: int = 155) -> int:
    span = hi - lo
    return lo + int(round(max(0, min(100, pct)) * span / 100))


@dataclass
class SettingsState:
    """On-device Settings overlay state. Volume is ALSA PCM; the rest persist to YAML."""

    page: str = "main"
    language: str = "English"
    muted: bool = False
    pcm: int = 115
    persona: str = "snarky"
    voice: str = "Ara"
    smarthome_enabled: bool = True
    mesh_enabled: bool = False
    auto_failover: bool = True
    companion_enabled: bool = True
    firewall_enabled: bool = True
    intercom_enabled: bool = True
    privacy_badge: str | None = None
    memory_lines: list[str] = field(default_factory=list)
    wifi_label: str = "offline"
    dirty: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def volume_pct(self) -> int:
        return pcm_to_percent(self.pcm)

    @property
    def voice_label(self) -> str:
        return voice_label(self.voice)

    def mark_dirty(self) -> None:
        self.dirty = True

    def close(self) -> bool:
        """Leave Settings. Return True if a live session should reconnect."""
        was_dirty = self.dirty
        self.page = "main"
        self.dirty = False
        return was_dirty


def _strip_secrets(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if str(key).lower() in SECRET_KEYS:
            continue
        if isinstance(value, dict):
            cleaned[key] = _strip_secrets(value)
        else:
            cleaned[key] = value
    return cleaned


def persist_settings(
    path: str | Path,
    *,
    voice: str | None = None,
    persona: str | None = None,
    language: str | None = None,
    smarthome_enabled: bool | None = None,
    mesh_enabled: bool | None = None,
    auto_failover: bool | None = None,
    companion_enabled: bool | None = None,
    firewall_enabled: bool | None = None,
    intercom_enabled: bool | None = None,
    extra_spot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge Settings into YAML. Never writes API keys, tokens, or Wi-Fi passwords."""
    config_path = Path(path)
    data: dict[str, Any] = {}
    if config_path.is_file():
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        if isinstance(loaded, dict):
            data = loaded
    data = _strip_secrets(data)
    if voice is not None:
        data.setdefault("voice", {})["name"] = voice
        data.setdefault("persona", {})["voice"] = voice
    if persona is not None:
        data.setdefault("persona", {})["preset"] = persona
    spot = data.setdefault("spot", {})
    if language is not None:
        spot["language"] = language
    if extra_spot:
        for key, value in extra_spot.items():
            if str(key).lower() not in SECRET_KEYS:
                spot[key] = value
    if smarthome_enabled is not None:
        data.setdefault("smarthome", {})["enabled"] = bool(smarthome_enabled)
    if mesh_enabled is not None:
        data.setdefault("mesh", {})["enabled"] = bool(mesh_enabled)
    if auto_failover is not None:
        data.setdefault("offline", {})["auto_failover"] = bool(auto_failover)
        data.setdefault("mesh", {})["auto_failover"] = bool(auto_failover)
    if companion_enabled is not None:
        data.setdefault("companion", {})["enabled"] = bool(companion_enabled)
    if firewall_enabled is not None:
        data.setdefault("firewall", {})["enabled"] = bool(firewall_enabled)
    if intercom_enabled is not None:
        data.setdefault("intercom", {})["enabled"] = bool(intercom_enabled)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return data


def load_spot_section(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {}
    config_path = Path(path)
    if not config_path.is_file():
        return {}
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def settings_from_config(raw: dict[str, Any], *, wifi_label: str = "offline") -> SettingsState:
    persona = str((raw.get("persona") or {}).get("preset") or "snarky")
    voice = str(
        (raw.get("persona") or {}).get("voice")
        or (raw.get("voice") or {}).get("name")
        or "Ara"
    )
    spot = raw.get("spot") or {}
    smarthome = raw.get("smarthome") or {}
    mesh = raw.get("mesh") or {}
    offline = raw.get("offline") or {}
    companion = raw.get("companion") or {}
    firewall = raw.get("firewall") or {}
    intercom = raw.get("intercom") or {}
    return SettingsState(
        language=str(spot.get("language") or "English"),
        persona=persona,
        voice=str(voice).capitalize() if voice else "Ara",
        smarthome_enabled=bool(smarthome.get("enabled", True)),
        mesh_enabled=bool(mesh.get("enabled", False)),
        auto_failover=bool(offline.get("auto_failover", mesh.get("auto_failover", True))),
        companion_enabled=bool(companion.get("enabled", True)),
        firewall_enabled=bool(firewall.get("enabled", True)),
        intercom_enabled=bool(intercom.get("enabled", True)),
        wifi_label=wifi_label,
    )


def apply_action(state: SettingsState, action: str | None) -> str | None:
    """Mutate Settings for a tap action. Returns a UI caption, or None if ignored."""
    if not action:
        return None
    if state.page == "usage":
        state.page = "more"
        return None
    if state.page == "memory":
        if action == "back":
            state.page = "more"
            return "IoT & Survival"
        return None
    if state.page == "firewall":
        if action == "back":
            state.page = "more"
            return "IoT & Survival"
        if action == "toggle":
            state.firewall_enabled = not state.firewall_enabled
            state.mark_dirty()
            return "Amazon blocked" if state.firewall_enabled else "Firewall off"
        return None
    if state.page == "main":
        if action == "more":
            state.page = "more"
            return "IoT & Survival"
        if action == "back":
            return "back"
        if action == "vol_down":
            state.pcm = max(55, state.pcm - 8)
            return f"Volume {state.volume_pct}%"
        if action == "vol_up":
            state.pcm = min(155, state.pcm + 8)
            return f"Volume {state.volume_pct}%"
        if action == "mute":
            state.muted = not state.muted
            return "Muted" if state.muted else "Mic live"
        if action == "persona":
            state.persona = next_in(PERSONAS, state.persona)
            state.mark_dirty()
            return f"Persona: {state.persona}"
        if action == "voice":
            state.voice = next_voice(state.voice)
            state.mark_dirty()
            return f"Voice: {state.voice_label}"
        if action == "language":
            state.language = next_in(LANGUAGES, state.language)
            state.mark_dirty()
            return f"Language: {state.language}"
        return None
    if state.page == "more":
        if action in {"main", "back"}:
            state.page = "main"
            return "Settings"
        if action == "ha":
            state.smarthome_enabled = not state.smarthome_enabled
            state.mark_dirty()
            return "Smart home on" if state.smarthome_enabled else "Smart home off"
        if action == "mesh":
            state.mesh_enabled = not state.mesh_enabled
            state.auto_failover = state.mesh_enabled or state.auto_failover
            state.mark_dirty()
            label = "Mesh / offline on" if state.mesh_enabled else "Mesh off"
            return label
        if action in {"voice_f", "voice_m", "voice_n"}:
            gender = action.split("_")[1].upper()
            state.voice = voice_for_gender(gender, state.voice)
            state.mark_dirty()
            return f"Voice: {state.voice_label}"
        if action == "usage":
            state.page = "usage"
            return "Usage & Reset"
        if action == "companion":
            state.companion_enabled = not state.companion_enabled
            state.mark_dirty()
            return "Companion on" if state.companion_enabled else "Companion off"
        if action == "memory":
            state.page = "memory"
            return "Memory"
        if action == "firewall":
            state.page = "firewall"
            return "Privacy"
    return None


def snapshot_persist(state: SettingsState) -> dict[str, Any]:
    return {
        "voice": state.voice,
        "persona": state.persona,
        "language": state.language,
        "smarthome_enabled": state.smarthome_enabled,
        "mesh_enabled": state.mesh_enabled,
        "auto_failover": state.auto_failover,
        "companion_enabled": state.companion_enabled,
        "firewall_enabled": state.firewall_enabled,
        "intercom_enabled": state.intercom_enabled,
    }


def merge_updates(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_updates(merged[key], value)
        else:
            merged[key] = value
    return merged
