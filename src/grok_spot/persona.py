"""Persona presets and system prompt generation."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from grok_spot.config import normalize_voice

BUILTIN_PERSONAS = ("snarky", "jarvis", "friendly", "helpful", "concise", "pirate")


@dataclass
class Persona:
    name: str
    display_name: str
    default_voice: str
    instructions: str


def _persona_dir() -> Path:
    return Path(__file__).resolve().parent / "personas"


def load_persona_file(path: Path) -> Persona:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Persona file {path} must contain a mapping")
    name = str(data.get("name") or path.stem)
    instructions = str(data.get("instructions") or "").strip()
    if not instructions:
        raise ValueError(f"Persona {name} is missing instructions")
    return Persona(
        name=name,
        display_name=str(data.get("display_name") or name),
        default_voice=str(data.get("default_voice") or "Ara"),
        instructions=instructions,
    )


def load_persona(name: str, extra_dirs: list[Path] | None = None) -> Persona:
    slug = name.strip().lower()
    search_dirs = list(extra_dirs or [])
    search_dirs.append(_persona_dir())
    for directory in search_dirs:
        candidate = directory / f"{slug}.yaml"
        if candidate.is_file():
            return load_persona_file(candidate)
    packaged = resources.files("grok_spot").joinpath("personas", f"{slug}.yaml")
    if packaged.is_file():
        with resources.as_file(packaged) as path:
            return load_persona_file(path)
    available = ", ".join(BUILTIN_PERSONAS)
    raise FileNotFoundError(f"Unknown persona '{name}'. Built-in presets: {available}")


def list_personas(extra_dirs: list[Path] | None = None) -> list[str]:
    names = set(BUILTIN_PERSONAS)
    for directory in [_persona_dir(), *(extra_dirs or [])]:
        if directory.is_dir():
            names.update(path.stem for path in directory.glob("*.yaml"))
    return sorted(names)


def resolve_voice(persona: Persona, configured_voice: str | None) -> str:
    return normalize_voice(configured_voice or persona.default_voice)


def build_system_prompt(
    persona: Persona,
    memory_summary: str,
    *,
    custom_instructions: str | None = None,
    extra_context: str | None = None,
    tool_names: list[str] | None = None,
) -> str:
    body = (custom_instructions or persona.instructions).strip()
    sections = [
        body,
        "",
        "Household context:",
        memory_summary.strip() or "No household memory stored yet.",
        "",
        "Speaking style: replies are spoken aloud on a small home device. Be concise.",
        "When you store or recall household details, use the memory tools.",
    ]
    if tool_names:
        sections.append("Available tools: " + ", ".join(tool_names) + ".")
    if extra_context:
        sections.extend(["", extra_context.strip()])
    return "\n".join(sections).strip() + "\n"


def persona_from_mapping(data: dict[str, Any]) -> Persona:
    return Persona(
        name=str(data["name"]),
        display_name=str(data.get("display_name") or data["name"]),
        default_voice=str(data.get("default_voice") or "Ara"),
        instructions=str(data["instructions"]).strip(),
    )
