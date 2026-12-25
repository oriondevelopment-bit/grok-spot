"""Procedural Grok Bot face renderer for the 480x480 round display.

All drawing is pygame vector primitives so the Echo Spot MT8163 can animate
the character at 30 FPS without sprite sheets or GPU shaders.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

# Palette: matte black field, ice-white metal, cyan energy.
BG = (6, 7, 10)
BG_INNER = (10, 12, 16)
METAL = (214, 222, 230)
METAL_DIM = (132, 142, 154)
METAL_SHADOW = (42, 48, 56)
VISOR = (12, 16, 22)
CYAN = (86, 232, 255)
CYAN_DIM = (36, 120, 140)
ICE = (236, 248, 255)
AMBER = (255, 176, 72)
AMBER_DIM = (140, 84, 28)
MUTED = (120, 126, 134)

DEMO_SEQUENCE = (
    ("idle", 2.6),
    ("listening", 2.2),
    ("thinking", 2.2),
    ("speaking", 2.4),
    ("snarky", 2.4),
)


@dataclass
class FacePose:
    mode: str
    persona: str
    breath: float
    blink: float
    glance_x: float
    glance_y: float
    eye_open: float
    eye_width: float
    brow_tilt: float
    smirk: float
    mouth: float
    ring_energy: float
    ring_phase: float
    alert: bool
    muted: bool
    audio_level: float


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if value < lo else hi if value > hi else value


def blink_amount(t: float) -> float:
    """Return 0.0 (open) .. 1.0 (closed) for a natural idle blink."""
    period = 3.7
    phase = t % period
    close_start = period - 0.22
    if phase >= close_start:
        x = (phase - close_start) / 0.22
        return math.sin(x * math.pi)
    # Occasional double-blink so idle does not feel metronomic.
    twin = t % 11.3
    if 8.05 <= twin <= 8.20:
        x = (twin - 8.05) / 0.15
        return math.sin(x * math.pi)
    return 0.0


def compute_pose(state: Any, t: float) -> FacePose:
    mode = str(getattr(state, "mode", "idle") or "idle").lower()
    persona = str(getattr(state, "persona", "snarky") or "snarky").lower()
    audio = _clamp(float(getattr(state, "audio_level", 0.0) or 0.0))
    muted = bool(getattr(state, "muted", False))
    timer_label = getattr(state, "timer_label", None)
    alert = mode in {"alert", "timer"} or bool(getattr(state, "alert", False))
    if timer_label and mode == "idle":
        alert = True

    breath = math.sin(t * 1.15)
    blink = blink_amount(t) if mode == "idle" and not muted else 0.0
    glance_x = 0.0
    glance_y = 0.0
    eye_open = 1.0
    eye_width = 1.0
    brow_tilt = 0.0
    smirk = 0.0
    mouth = 0.0
    ring_energy = 0.28 + 0.06 * (0.5 + 0.5 * breath)
    ring_phase = t * 0.55

    if muted:
        eye_open = 0.35
        ring_energy = 0.12
        glance_y = 0.15
    elif mode == "listening":
        eye_open = 1.38
        eye_width = 1.12
        glance_y = -0.38
        ring_energy = 0.62 + 0.38 * audio
        ring_phase = t * 1.4
        mouth = 0.08
    elif mode == "thinking":
        eye_open = 0.48
        eye_width = 0.88
        glance_x = math.sin(t * 3.4) * 0.95
        glance_y = -0.08 + 0.06 * math.sin(t * 2.1)
        ring_energy = 0.48 + 0.18 * (0.5 + 0.5 * math.sin(t * 4.0))
        ring_phase = t * 2.6
        mouth = 0.04
    elif mode in {"speaking", "snarky"}:
        bounce = 0.55 + 0.45 * abs(math.sin(t * 9.5))
        energy = max(audio, 0.22) * bounce
        eye_open = 1.0 + 0.16 * energy
        glance_y = -0.04 * energy
        mouth = 0.18 + 0.82 * energy
        ring_energy = 0.42 + 0.5 * energy
        ring_phase = t * 1.8
        if persona == "snarky" or mode == "snarky":
            smirk = 0.85
            brow_tilt = 0.7
            glance_x = 0.18
    elif alert:
        pulse = 0.5 + 0.5 * math.sin(t * 6.0)
        eye_open = 1.22
        eye_width = 1.1
        glance_y = -0.12
        ring_energy = 0.55 + 0.4 * pulse
        ring_phase = t * 2.2
        mouth = 0.1
    else:
        glance_x = math.sin(t * 0.35) * 0.28
        glance_y = math.sin(t * 0.27) * 0.08
        if persona == "snarky":
            smirk = 0.25
            brow_tilt = 0.18

    return FacePose(
        mode=mode,
        persona=persona,
        breath=breath,
        blink=blink,
        glance_x=glance_x,
        glance_y=glance_y,
        eye_open=eye_open,
        eye_width=eye_width,
        brow_tilt=brow_tilt,
        smirk=smirk,
        mouth=mouth,
        ring_energy=ring_energy,
        ring_phase=ring_phase,
        alert=alert,
        muted=muted,
        audio_level=audio,
    )


def _rgba(color: tuple[int, int, int], alpha: int) -> tuple[int, int, int, int]:
    return (color[0], color[1], color[2], max(0, min(255, alpha)))


def _draw_glow_circle(pygame, surface, center, radius, color, width, glow=10) -> None:
    cx, cy = center
    for i in range(glow, 0, -2):
        alpha = int(18 + 10 * (1 - i / max(glow, 1)))
        pygame.draw.circle(surface, _rgba(color, alpha), (cx, cy), radius + i, max(1, width))
    pygame.draw.circle(surface, color, (cx, cy), radius, width)


def _draw_orbital_ring(pygame, surface, pose: FacePose, size: int) -> None:
    cx = cy = size // 2
    radius = size // 2 - 14
    color = AMBER if pose.alert and pose.mode not in {"listening", "thinking", "speaking", "snarky"} else CYAN
    if pose.muted:
        color = MUTED
    base_alpha = int(50 + 140 * pose.ring_energy)
    pygame.draw.circle(surface, _rgba(color, max(40, base_alpha // 3)), (cx, cy), radius, 2)
    _draw_glow_circle(pygame, surface, (cx, cy), radius, color, 3, glow=8)

    # Rotating energy arc.
    rect = pygame.Rect(cx - radius, cy - radius, radius * 2, radius * 2)
    start = pose.ring_phase
    span = 0.7 + 0.8 * pose.ring_energy
    pygame.draw.arc(surface, color, rect, start, start + span, 5)
    pygame.draw.arc(surface, ICE, rect, start + 0.08, start + 0.22, 2)

    # Diagonal slash ticks on the orbit — a quiet Grok-like accent.
    for offset in (0.0, math.pi):
        angle = pose.ring_phase * 0.35 + offset
        x1 = cx + int(math.cos(angle) * (radius - 10))
        y1 = cy + int(math.sin(angle) * (radius - 10))
        x2 = cx + int(math.cos(angle) * (radius + 8))
        y2 = cy + int(math.sin(angle) * (radius + 8))
        pygame.draw.line(surface, ICE, (x1, y1), (x2, y2), 2)


def _draw_eye(pygame, surface, cx, cy, pose: FacePose, side: int) -> None:
    open_amt = pose.eye_open * (1.0 - pose.blink)
    width = int(34 * pose.eye_width)
    height = max(2, int(22 * open_amt))
    gx = int(pose.glance_x * 7)
    gy = int(pose.glance_y * 6)
    color = MUTED if pose.muted else (AMBER if pose.alert and pose.mode == "idle" else CYAN)

    glow = pygame.Surface((width + 28, height + 28), pygame.SRCALPHA)
    pygame.draw.ellipse(glow, _rgba(color, 55), glow.get_rect())
    surface.blit(glow, glow.get_rect(center=(cx, cy)))

    eye_rect = pygame.Rect(0, 0, width, height)
    eye_rect.center = (cx, cy)
    pygame.draw.ellipse(surface, color, eye_rect)
    if height > 6:
        iris = pygame.Rect(0, 0, max(6, width // 3), max(4, height // 2))
        iris.center = (cx + gx, cy + gy)
        pygame.draw.ellipse(surface, ICE, iris)
        highlight = pygame.Rect(0, 0, 5, 5)
        highlight.center = (cx + gx - 4, cy + gy - 3)
        pygame.draw.ellipse(surface, (255, 255, 255), highlight)

    # Snarky brow: the bot's left brow (viewer's right? keep viewer's left as bot right)
    if pose.brow_tilt > 0.05 and height > 4:
        tilt = pose.brow_tilt * (1 if side < 0 else -0.35)
        y = cy - height // 2 - 12
        x0 = cx - width // 2
        x1 = cx + width // 2
        pygame.draw.line(
            surface,
            METAL,
            (x0, int(y + tilt * 7)),
            (x1, int(y - tilt * 5)),
            3,
        )


def _draw_mouth(pygame, surface, cx, cy, pose: FacePose) -> None:
    bars = 9
    spacing = 10
    total = (bars - 1) * spacing
    base_y = cy
    color = MUTED if pose.muted else (AMBER if pose.alert and pose.mode == "idle" else CYAN)
    for i in range(bars):
        x = cx - total // 2 + i * spacing
        envelope = math.sin((i / (bars - 1)) * math.pi)
        wave = 0.35 + 0.65 * abs(math.sin(pose.ring_phase * 3.0 + i * 0.7))
        height = 3 + int(26 * pose.mouth * envelope * wave)
        if pose.smirk:
            # Lift the right side into a small smirk.
            height = int(height * (0.55 + 0.9 * (i / (bars - 1)) * pose.smirk + 0.25))
            base = base_y - int(pose.smirk * 6 * (i / (bars - 1)))
        else:
            base = base_y
        pygame.draw.line(surface, color, (x, base - height // 2), (x, base + height // 2), 3)


def draw_grok_bot(
    pygame,
    surface,
    state: Any,
    t: float,
    *,
    size: int = 480,
    show_captions: bool = True,
    show_clock: bool = True,
    fonts: dict[str, Any] | None = None,
    circular: bool = True,
    transparent: bool = False,
) -> FacePose:
    """Draw one animation frame of the Grok Bot onto ``surface``."""
    pose = compute_pose(state, t)
    if transparent:
        surface.fill((0, 0, 0, 0))
    else:
        surface.fill(BG)

    cx = cy = size // 2
    float_y = int(pose.breath * 4)
    head_cy = cy - 36 + float_y

    if circular:
        pygame.draw.circle(surface, BG_INNER, (cx, cy), size // 2 - 2)
    else:
        surface.fill(BG_INNER)

    _draw_orbital_ring(pygame, surface, pose, size)

    # Helmet / visor head.
    helmet = pygame.Rect(0, 0, 220, 228)
    helmet.center = (cx, head_cy)
    pygame.draw.ellipse(surface, METAL_SHADOW, helmet.inflate(10, 10))
    pygame.draw.ellipse(surface, (28, 32, 38), helmet)
    pygame.draw.ellipse(surface, METAL, helmet, 3)

    # Soft metallic highlight on the crown.
    highlight = pygame.Rect(0, 0, 140, 42)
    highlight.center = (cx - 16, head_cy - 78)
    shine = pygame.Surface((highlight.w, highlight.h), pygame.SRCALPHA)
    pygame.draw.ellipse(shine, _rgba(ICE, 28), shine.get_rect())
    surface.blit(shine, highlight)

    visor = pygame.Rect(0, 0, 168, 124)
    visor.center = (cx, head_cy + 6)
    pygame.draw.rect(surface, VISOR, visor, border_radius=34)
    pygame.draw.rect(surface, METAL_DIM, visor, 2, border_radius=34)

    if pose.mode == "thinking":
        orbit = visor.inflate(28, 28)
        pygame.draw.arc(surface, CYAN, orbit, pose.ring_phase, pose.ring_phase + 1.15, 3)
        pygame.draw.arc(surface, ICE, orbit, pose.ring_phase + 0.1, pose.ring_phase + 0.28, 2)

    # Diagonal slash across the visor.
    slash_color = CYAN_DIM if not pose.muted else METAL_SHADOW
    pygame.draw.line(
        surface,
        slash_color,
        (visor.left + 18, visor.top + 16),
        (visor.right - 22, visor.bottom - 18),
        2,
    )
    pygame.draw.line(
        surface,
        ICE if not pose.muted else MUTED,
        (visor.left + 22, visor.top + 16),
        (visor.left + 58, visor.top + 16),
        2,
    )

    eye_y = head_cy - 8 + int(pose.glance_y * 2)
    _draw_eye(pygame, surface, cx - 38, eye_y, pose, side=-1)
    _draw_eye(pygame, surface, cx + 38, eye_y, pose, side=1)
    _draw_mouth(pygame, surface, cx, head_cy + 42, pose)

    fonts = fonts or {}
    font_time = fonts.get("time")
    font_date = fonts.get("date")
    font_small = fonts.get("small")

    # Bedside clock sits under the bot so the face stays the hero.
    if show_clock and font_time and font_date and pose.mode == "idle" and not pose.muted:
        now = datetime.now()
        hour = now.strftime("%I").lstrip("0") or "12"
        time_text = f"{hour}:{now.strftime('%M')}"
        date_text = f"{now.strftime('%a')} {now.day} {now.strftime('%b')}"
        time_surf = font_time.render(time_text, True, ICE)
        date_surf = font_date.render(date_text, True, METAL_DIM)
        surface.blit(time_surf, time_surf.get_rect(center=(cx, size - 86)))
        surface.blit(date_surf, date_surf.get_rect(center=(cx, size - 58)))
    elif font_small and (pose.mode != "idle" or pose.muted or pose.alert):
        label = "Muted" if pose.muted else ("Alert" if pose.alert and pose.mode in {"idle", "alert"} else pose.mode.capitalize())
        if pose.mode == "snarky" or (pose.mode == "speaking" and pose.persona == "snarky"):
            label = "Snarky"
        label_surf = font_small.render(label, True, METAL_DIM)
        surface.blit(label_surf, label_surf.get_rect(center=(cx, 46)))

    caption = str(getattr(state, "caption", "") or "").strip()
    mode_labels = {pose.mode, pose.mode.capitalize(), "Listening", "Thinking", "Speaking", "Snarky", "Alert"}
    if show_captions and caption and caption not in mode_labels and font_small and pose.mode != "idle":
        if len(caption) > 36:
            caption = caption[:33] + "..."
        cap = font_small.render(caption, True, METAL)
        surface.blit(cap, cap.get_rect(center=(cx, size - 52)))

    timer_label = getattr(state, "timer_label", None)
    if timer_label and font_small:
        pill = font_small.render(str(timer_label), True, (20, 14, 8))
        rect = pill.get_rect(center=(cx, size - 28 if pose.mode != "idle" else size - 28))
        pad = pygame.Rect(rect.x - 12, rect.y - 5, rect.w + 24, rect.h + 10)
        pygame.draw.rect(surface, AMBER, pad, border_radius=12)
        surface.blit(pill, rect)

    if circular:
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        mask.fill((0, 0, 0, 0))
        pygame.draw.circle(mask, (255, 255, 255, 255), (cx, cy), size // 2 - 1)
        surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        if not transparent:
            # Keep the corners black for the physical round panel / window.
            corners = pygame.Surface((size, size), pygame.SRCALPHA)
            corners.fill((0, 0, 0, 255))
            pygame.draw.circle(corners, (0, 0, 0, 0), (cx, cy), size // 2 - 1)
            surface.blit(corners, (0, 0))

    return pose


def load_fonts(pygame, size: int = 480) -> dict[str, Any]:
    scale = size / 480.0
    return {
        "time": pygame.font.SysFont("DejaVu Sans", max(16, int(28 * scale)), bold=True),
        "date": pygame.font.SysFont("DejaVu Sans", max(12, int(16 * scale))),
        "small": pygame.font.SysFont("DejaVu Sans", max(12, int(16 * scale))),
    }
