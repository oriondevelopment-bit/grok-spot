"""480x480 Settings, More, and Usage-ring drawing for pygame / framebuffer."""

from __future__ import annotations

from typing import Any

from grok_spot.spot_settings import SettingsState
from grok_spot.usage import UsageSnapshot

CYAN = (110, 220, 255)
ICE = (240, 248, 255)
MUTE_BG = (95, 26, 32)
MUTE_BD = (230, 80, 90)
LIVE_BG = (20, 52, 40)
LIVE_BD = (70, 200, 140)
PILL_BG = (20, 32, 46)
PILL_BD = (70, 140, 185)
PANEL = (8, 12, 18)
RING = (36, 70, 96)
DIM = (145, 165, 185)
GOLD = (255, 176, 32)
ON_BG = (18, 56, 48)
OFF_BG = (40, 28, 32)


def _pill(pygame, surf, fonts, rect, bg, border, label, fg=ICE) -> None:
    pygame.draw.rect(surf, bg, rect, border_radius=16)
    pygame.draw.rect(surf, border, rect, width=2, border_radius=16)
    font = fonts[1]
    txt = font.render(label, True, fg)
    surf.blit(txt, txt.get_rect(center=rect.center))


def draw_settings(pygame, surf, fonts, state: SettingsState) -> None:
    """Page main — layout matches the live Echo Spot overlay."""
    title_f, btn_f, small_f = fonts
    surf.fill((*PANEL, 255) if surf.get_flags() & pygame.SRCALPHA else PANEL)
    pygame.draw.circle(surf, RING, (240, 240), 234, 3)
    t = title_f.render("GROK SPOT", True, CYAN)
    surf.blit(t, t.get_rect(center=(240, 68)))
    badge = getattr(state, "privacy_badge", None)
    hint = "Tap title for IoT  •  Tap BACK to apply" if not state.dirty else "Tap BACK to apply"
    line = f"Wi-Fi {state.wifi_label}"
    if badge:
        line = f"{badge}  •  {line}"
    sub = small_f.render(f"{line}  •  {hint}" if not badge else f"{line}", True, DIM)
    surf.blit(sub, sub.get_rect(center=(240, 100)))
    if badge:
        _privacy_pill(pygame, surf, fonts, badge, y=28)

    _pill(pygame, surf, fonts, pygame.Rect(72, 130, 90, 50), PILL_BG, PILL_BD, "−")
    _pill(pygame, surf, fonts, pygame.Rect(318, 130, 90, 50), PILL_BG, PILL_BD, "+")
    vol_txt = btn_f.render(f"Vol {state.volume_pct}%", True, ICE)
    surf.blit(vol_txt, vol_txt.get_rect(center=(240, 155)))

    mute_bg, mute_bd = (MUTE_BG, MUTE_BD) if state.muted else (LIVE_BG, LIVE_BD)
    _pill(pygame, surf, fonts, pygame.Rect(68, 198, 162, 50), mute_bg, mute_bd, "MUTED" if state.muted else "MIC LIVE")
    _pill(pygame, surf, fonts, pygame.Rect(248, 198, 164, 50), (22, 34, 52), (95, 150, 215), state.persona.upper())

    _pill(pygame, surf, fonts, pygame.Rect(68, 264, 162, 50), (22, 34, 52), (110, 185, 225), state.voice_label)
    _pill(pygame, surf, fonts, pygame.Rect(248, 264, 164, 50), (22, 34, 52), (110, 185, 225), state.language)

    label = "APPLY & BACK" if state.dirty else "BACK"
    _pill(pygame, surf, fonts, pygame.Rect(130, 342, 220, 52), (32, 64, 88), CYAN, label)


def draw_more(pygame, surf, fonts, state: SettingsState) -> None:
    title_f, btn_f, small_f = fonts
    surf.fill((*PANEL, 255) if surf.get_flags() & pygame.SRCALPHA else PANEL)
    pygame.draw.circle(surf, RING, (240, 240), 234, 3)
    t = title_f.render("IOT + SURVIVAL", True, CYAN)
    surf.blit(t, t.get_rect(center=(240, 64)))
    sub = small_f.render("HA / MQTT / Matter  •  NOIC mesh  •  Usage", True, DIM)
    surf.blit(sub, sub.get_rect(center=(240, 96)))

    ha_bg = ON_BG if state.smarthome_enabled else OFF_BG
    mesh_bg = ON_BG if state.mesh_enabled else OFF_BG
    _pill(pygame, surf, fonts, pygame.Rect(68, 128, 162, 50), ha_bg, LIVE_BD if state.smarthome_enabled else MUTE_BD,
          "HA ON" if state.smarthome_enabled else "HA OFF")
    _pill(pygame, surf, fonts, pygame.Rect(248, 128, 164, 50), mesh_bg, LIVE_BD if state.mesh_enabled else MUTE_BD,
          "MESH ON" if state.mesh_enabled else "MESH OFF")

    _pill(pygame, surf, fonts, pygame.Rect(68, 198, 96, 50), (22, 34, 52), (110, 185, 225), "FEMALE")
    _pill(pygame, surf, fonts, pygame.Rect(176, 198, 126, 50), (22, 34, 52), (110, 185, 225), "MALE")
    _pill(pygame, surf, fonts, pygame.Rect(314, 198, 96, 50), (22, 34, 52), (110, 185, 225), "NEUTRAL")

    _pill(pygame, surf, fonts, pygame.Rect(68, 264, 162, 50), (32, 48, 28), GOLD, "USAGE")
    comp_bg = ON_BG if state.companion_enabled else OFF_BG
    _pill(
        pygame,
        surf,
        fonts,
        pygame.Rect(248, 264, 164, 50),
        comp_bg,
        LIVE_BD if state.companion_enabled else MUTE_BD,
        "COMPANION" if state.companion_enabled else "COMP OFF",
    )
    _pill(pygame, surf, fonts, pygame.Rect(52, 338, 112, 52), (22, 34, 52), (110, 185, 225), "MEMORY")
    _pill(pygame, surf, fonts, pygame.Rect(176, 338, 128, 52), (32, 64, 88), CYAN, "BACK")
    fw_bg = ON_BG if state.firewall_enabled else OFF_BG
    _pill(
        pygame,
        surf,
        fonts,
        pygame.Rect(316, 338, 112, 52),
        fw_bg,
        LIVE_BD if state.firewall_enabled else MUTE_BD,
        "PRIVACY",
    )


def draw_usage_ring(pygame, surf, fonts, usage: UsageSnapshot, *, t: float = 0.0) -> None:
    title_f, btn_f, small_f = fonts
    surf.fill((*PANEL, 255) if surf.get_flags() & pygame.SRCALPHA else PANEL)
    pygame.draw.circle(surf, RING, (240, 240), 234, 3)
    pygame.draw.circle(surf, (18, 28, 38), (240, 240), 168, 0)
    pygame.draw.circle(surf, (28, 40, 52), (240, 240), 168, 8)

    fraction = usage.fraction_used
    # Sweep from 12 o'clock clockwise.
    start = -90
    end = start + int(360 * fraction)
    if fraction > 0:
        rect = pygame.Rect(72, 72, 336, 336)
        pygame.draw.arc(surf, GOLD if fraction > 0.85 else CYAN, rect, _rad(start), _rad(end), 18)

    remain = usage.remaining_minutes
    used = usage.used_minutes
    t = title_f.render("USAGE", True, CYAN)
    surf.blit(t, t.get_rect(center=(240, 150)))
    big = btn_f.render(f"{int(remain)} min", True, ICE)
    surf.blit(big, big.get_rect(center=(240, 210)))
    sub = small_f.render(f"{used:.0f} / {usage.allowance_minutes:.0f} min local estimate", True, DIM)
    surf.blit(sub, sub.get_rect(center=(240, 248)))
    days = usage.seconds_to_reset / 86400.0
    reset = small_f.render(f"Reset in {days:.1f} days  •  tap to close", True, DIM)
    surf.blit(reset, reset.get_rect(center=(240, 330)))
    note = small_f.render("Not billed xAI data — on-device counter", True, (120, 132, 148))
    surf.blit(note, note.get_rect(center=(240, 362)))


def _rad(deg: float) -> float:
    import math

    return deg * math.pi / 180.0


def draw_companion_steps(pygame, surf, fonts, steps: list[dict[str, Any]]) -> None:
    """Compact step list used as an overlay while an agent run is in flight."""
    if not steps:
        return
    small = fonts[2] if len(fonts) > 2 else fonts[0]
    y = 86
    for item in steps[-4:]:
        status = str(item.get("status") or "")
        mark = "●" if status == "running" else "✓" if status == "done" else "!"
        color = CYAN if status == "running" else LIVE_BD if status == "done" else MUTE_BD
        label = f"{mark} {item.get('title') or ''}"
        if len(label) > 34:
            label = label[:31] + "..."
        txt = small.render(label, True, color)
        surf.blit(txt, txt.get_rect(center=(240, y)))
        y += 22


def _privacy_pill(pygame, surf, fonts, label: str, *, y: int = 28) -> None:
    small = fonts[2] if len(fonts) > 2 else fonts[0]
    mesh = label == "OFFLINE MESH"
    fg = GOLD if mesh else CYAN
    txt = small.render(label, True, fg)
    rect = txt.get_rect(center=(240, y))
    pad = pygame.Rect(rect.x - 10, rect.y - 4, rect.w + 20, rect.h + 8)
    pygame.draw.rect(surf, (12, 20, 28), pad, border_radius=12)
    pygame.draw.rect(surf, fg, pad, width=1, border_radius=12)
    surf.blit(txt, rect)


def draw_memory_panel(pygame, surf, fonts, state: SettingsState) -> None:
    title_f, btn_f, small_f = fonts
    surf.fill((*PANEL, 255) if surf.get_flags() & pygame.SRCALPHA else PANEL)
    pygame.draw.circle(surf, RING, (240, 240), 234, 3)
    t = title_f.render("MEMORY", True, CYAN)
    surf.blit(t, t.get_rect(center=(240, 64)))
    sub = small_f.render("Plain-text MEMORY.md  •  SQLite twin", True, DIM)
    surf.blit(sub, sub.get_rect(center=(240, 96)))
    lines = list(getattr(state, "memory_lines", None) or ["Memory is empty"])
    y = 140
    for line in lines[:8]:
        txt = small_f.render(line[:40], True, ICE)
        surf.blit(txt, txt.get_rect(center=(240, y)))
        y += 22
    _pill(pygame, surf, fonts, pygame.Rect(130, 342, 220, 52), (32, 64, 88), CYAN, "BACK")


def draw_firewall_panel(pygame, surf, fonts, state: SettingsState) -> None:
    title_f, btn_f, small_f = fonts
    surf.fill((*PANEL, 255) if surf.get_flags() & pygame.SRCALPHA else PANEL)
    pygame.draw.circle(surf, RING, (240, 240), 234, 3)
    t = title_f.render("PRIVACY", True, CYAN)
    surf.blit(t, t.get_rect(center=(240, 64)))
    badge = "LOCAL ONLY" if state.firewall_enabled else "CLOUD ON"
    if getattr(state, "privacy_badge", None):
        badge = state.privacy_badge or badge
    _privacy_pill(pygame, surf, fonts, badge, y=108)
    mode = "Cloud-Disconnected Mode" if state.firewall_enabled else "Local-Only Mode off"
    sub = small_f.render(mode, True, DIM)
    surf.blit(sub, sub.get_rect(center=(240, 138)))
    fw_bg = ON_BG if state.firewall_enabled else OFF_BG
    _pill(
        pygame,
        surf,
        fonts,
        pygame.Rect(68, 198, 344, 50),
        fw_bg,
        LIVE_BD if state.firewall_enabled else MUTE_BD,
        "LOCAL ONLY" if state.firewall_enabled else "CLOUD ON",
    )
    note = small_f.render("Dry-run default  •  nft table inet grok_spot", True, DIM)
    surf.blit(note, note.get_rect(center=(240, 280)))
    _pill(pygame, surf, fonts, pygame.Rect(130, 342, 220, 52), (32, 64, 88), CYAN, "BACK")


def draw_settings_page(
    pygame,
    surf,
    fonts,
    state: SettingsState,
    *,
    usage: UsageSnapshot | None = None,
    t: float = 0.0,
) -> None:
    if state.page == "usage" and usage is not None:
        draw_usage_ring(pygame, surf, fonts, usage, t=t)
        return
    if state.page == "memory":
        draw_memory_panel(pygame, surf, fonts, state)
        return
    if state.page == "firewall":
        draw_firewall_panel(pygame, surf, fonts, state)
        return
    if state.page == "more":
        draw_more(pygame, surf, fonts, state)
        return
    draw_settings(pygame, surf, fonts, state)
