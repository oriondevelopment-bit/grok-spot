"""Procedural Napster-headset Grok Bot renderer for the 480x480 round display.

The character is drawn with pygame vector primitives at 2x supersampling, then
smoothscaled so the Echo Spot panel gets crisp black outlines without sprites.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

# Palette matched to the sidera-tap headset bot.
OUTLINE = (11, 14, 20)  # #0B0E14
HEAD = (125, 134, 148)  # #7D8694
HEAD_RIM = (148, 157, 170)
HEAD_SHADE = (104, 114, 128)
CIRCUIT = (158, 172, 190)  # low-contrast slate/silver-blue chin traces
CIRCUIT_PAD = (176, 188, 204)
HP = (38, 43, 51)  # #262B33
HP_INNER = (27, 31, 38)  # #1B1F26
HP_PAD = (46, 52, 62)
CYAN = (20, 220, 255)  # #14DCFF
CYAN_SOFT = (90, 232, 255)
EYE = (20, 30, 43)  # #141E2B
EYE_SHINE = (198, 208, 220)
BG = (8, 11, 16)  # #080B10
ICE = (236, 242, 248)
METAL_DIM = (132, 142, 154)
AMBER = (255, 176, 32)  # #FFB020
MUTED = (120, 126, 134)
MOUTH_FILL = (18, 22, 30)

DEMO_SEQUENCE = (
    ("idle", 2.6),
    ("listening", 2.2),
    ("thinking", 2.2),
    ("speaking", 2.4),
    ("snarky", 2.4),
)

SUPERSAMPLE = 2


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
    lid: float
    smirk: float
    mouth: float
    ring_energy: float
    ring_phase: float
    alert: bool
    muted: bool
    audio_level: float
    head_lift: float
    bounce: float
    left_wave: float
    right_pill: float
    ear_color: tuple[int, int, int]
    wink: float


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
    lid = 0.42  # signature half-lidded rest pose
    smirk = 0.72
    mouth = 0.0
    ring_energy = 0.0
    ring_phase = t * 0.55
    head_lift = 0.0
    bounce = 0.0
    left_wave = 0.55 + 0.12 * (0.5 + 0.5 * breath)
    right_pill = 0.62 + 0.10 * (0.5 + 0.5 * math.sin(t * 1.4))
    ear_color = CYAN
    wink = 0.0

    if muted:
        eye_open = 0.28
        lid = 0.8
        smirk = 0.2
        left_wave = 0.12
        right_pill = 0.12
        ear_color = MUTED
    elif mode == "listening":
        eye_open = 1.22
        lid = 0.18
        glance_y = -0.12
        smirk = 0.45
        head_lift = -6.0
        left_wave = 0.55 + 0.45 * audio
        right_pill = 0.5 + 0.3 * audio
        ring_energy = 0.55 + 0.45 * audio
        ring_phase = t * 1.6
    elif mode == "thinking":
        eye_open = 0.52
        lid = 0.62
        glance_x = math.sin(t * 3.4) * 0.9
        glance_y = -0.04
        smirk = 0.38
        left_wave = 0.25 + 0.7 * (0.5 + 0.5 * math.sin(t * 5.0))
        right_pill = 0.25 + 0.7 * (0.5 + 0.5 * math.sin(t * 5.0 + math.pi))
        ring_energy = 0.22
    elif mode in {"speaking", "snarky"}:
        beat = abs(math.sin(t * 9.2))
        energy = max(audio, 0.22) * (0.55 + 0.45 * beat)
        eye_open = 0.95 + 0.12 * energy
        lid = 0.28
        mouth = 0.16 + 0.84 * energy
        bounce = 3.2 * energy
        left_wave = 0.4 + 0.6 * energy
        right_pill = 0.4 + 0.6 * energy
        ring_energy = 0.28 + 0.4 * energy
        smirk = 0.55
        if persona == "snarky" or mode == "snarky":
            lid = 0.48
            smirk = 0.95
            glance_x = 0.12
    elif mode == "wink":
        wink = 1.0
        eye_open = 1.12
        lid = 0.22
        smirk = 0.98
        bounce = 2.2
        ring_energy = 0.7
        ear_color = CYAN
    elif mode == "companion":
        eye_open = 0.7
        lid = 0.45
        glance_x = math.sin(t * 2.4) * 0.5
        smirk = 0.55
        ring_energy = 0.4 + 0.3 * (0.5 + 0.5 * math.sin(t * 4.0))
        left_wave = 0.4 + 0.4 * (0.5 + 0.5 * math.sin(t * 5.0))
    elif mode == "offline":
        lid = 0.55
        smirk = 0.4
        ear_color = AMBER
        ring_energy = 0.35
    elif alert:
        pulse = 0.5 + 0.5 * math.sin(t * 6.0)
        eye_open = 1.28
        lid = 0.08
        bounce = 4.0 * pulse
        left_wave = 0.45 + 0.55 * pulse
        right_pill = 0.45 + 0.55 * pulse
        ear_color = AMBER
        ring_energy = 0.5 + 0.4 * pulse
        smirk = 0.3
    else:
        glance_x = math.sin(t * 0.35) * 0.22
        glance_y = math.sin(t * 0.27) * 0.06
        if persona == "snarky":
            lid = 0.46
            smirk = 0.82

    return FacePose(
        mode=mode,
        persona=persona,
        breath=breath,
        blink=blink,
        glance_x=glance_x,
        glance_y=glance_y,
        eye_open=eye_open,
        eye_width=eye_width,
        lid=lid,
        smirk=smirk,
        mouth=mouth,
        ring_energy=ring_energy,
        ring_phase=ring_phase,
        alert=alert,
        muted=muted,
        audio_level=audio,
        head_lift=head_lift,
        bounce=bounce,
        left_wave=left_wave,
        right_pill=right_pill,
        ear_color=ear_color,
        wink=wink,
    )


def _rgba(color: tuple[int, int, int], alpha: int) -> tuple[int, int, int, int]:
    return (color[0], color[1], color[2], max(0, min(255, alpha)))


def _s(value: float, scale: int) -> int:
    return int(round(value * scale))


def _aa_circle(pygame, gfx, surface, color, center, radius, width=0) -> None:
    cx, cy = int(center[0]), int(center[1])
    radius = max(1, int(radius))
    if width <= 0:
        gfx.filled_circle(surface, cx, cy, radius, color)
        gfx.aacircle(surface, cx, cy, radius, color)
        return
    pygame.draw.circle(surface, color, (cx, cy), radius, width)
    gfx.aacircle(surface, cx, cy, radius, color)
    if radius - width > 0:
        gfx.aacircle(surface, cx, cy, radius - width, color)


def _aa_polygon(pygame, gfx, surface, color, points, width=0) -> None:
    pts = [(int(x), int(y)) for x, y in points]
    if len(pts) < 3:
        return
    if width <= 0:
        gfx.filled_polygon(surface, pts, color)
        gfx.aapolygon(surface, pts, color)
    else:
        pygame.draw.polygon(surface, color, pts, width)
        gfx.aapolygon(surface, pts, color)


def _rounded_rect(pygame, surface, color, rect, radius, width=0) -> None:
    pygame.draw.rect(surface, color, rect, width, border_radius=max(1, int(radius)))


def _draw_headband(pygame, gfx, surface, cx, cy, scale, bounce) -> None:
    # Chunky double-rail band with a clear gap above the crown.
    band = pygame.Rect(0, 0, _s(308, scale), _s(292, scale))
    band.center = (_s(cx, scale), _s(cy - 36 + bounce * 0.25, scale))
    outline = band.inflate(_s(12, scale), _s(12, scale))
    pygame.draw.arc(surface, OUTLINE, outline, 0.12, math.pi - 0.12, _s(28, scale))
    pygame.draw.arc(surface, HP, band, 0.16, math.pi - 0.16, _s(20, scale))
    inner = band.inflate(-_s(22, scale), -_s(22, scale))
    pygame.draw.arc(surface, OUTLINE, inner.inflate(_s(6, scale), _s(6, scale)), 0.22, math.pi - 0.22, _s(12, scale))
    pygame.draw.arc(surface, HP_INNER, inner, 0.26, math.pi - 0.26, _s(8, scale))
    pygame.draw.arc(surface, HP_PAD, band.inflate(-_s(6, scale), -_s(6, scale)), 0.85, 2.25, _s(3, scale))


def _draw_earcup(pygame, gfx, surface, rect, scale, *, side: str, pose: FacePose) -> None:
    radius = _s(16, scale)
    outline = rect.inflate(_s(6, scale), _s(6, scale))
    _rounded_rect(pygame, surface, OUTLINE, outline, radius + _s(2, scale))
    _rounded_rect(pygame, surface, HP, rect, radius)
    pad = rect.inflate(-_s(10, scale), -_s(14, scale))
    _rounded_rect(pygame, surface, HP_INNER, pad, _s(12, scale))
    # Outer cup ridge.
    ridge = rect.inflate(-_s(4, scale), -_s(4, scale))
    _rounded_rect(pygame, surface, HP_PAD, ridge, _s(14, scale), width=max(1, _s(2, scale)))

    glow = pose.ear_color
    if side == "left":
        _draw_left_waves(pygame, gfx, surface, rect, scale, pose, glow)
    else:
        _draw_right_pill(pygame, gfx, surface, rect, scale, pose, glow)


def _draw_left_waves(pygame, gfx, surface, rect, scale, pose: FacePose, color) -> None:
    cx = rect.centerx + _s(2, scale)
    cy = rect.centery
    energy = _clamp(pose.left_wave)
    # Three curved sound-wave arcs opening toward the left, plus a status dot.
    specs = (
        (_s(12, scale), 0.55),
        (_s(20, scale), 0.78),
        (_s(29, scale), 1.00),
    )
    for radius, weight in specs:
        lit = energy * weight
        if lit < 0.08:
            continue
        alpha_color = color if lit > 0.35 else tuple(int(c * 0.55) for c in color)
        wave_rect = pygame.Rect(0, 0, radius * 2, int(radius * 1.7))
        wave_rect.center = (cx - _s(2, scale), cy)
        width = max(2, _s(3.2, scale))
        pygame.draw.arc(surface, alpha_color, wave_rect, math.pi * 0.62, math.pi * 1.38, width)
    dot_r = max(2, _s(3.2, scale))
    gfx.filled_circle(surface, cx + _s(8, scale), cy, dot_r, color)
    gfx.aacircle(surface, cx + _s(8, scale), cy, dot_r, color)


def _draw_right_pill(pygame, gfx, surface, rect, scale, pose: FacePose, color) -> None:
    energy = _clamp(pose.right_pill)
    pill_h = int(_s(46, scale) * (0.72 + 0.28 * energy))
    pill_w = max(4, _s(11, scale))
    pill = pygame.Rect(0, 0, pill_w, pill_h)
    pill.center = (rect.centerx + _s(2, scale), rect.centery)
    glow = pill.inflate(_s(8, scale), _s(8, scale))
    glow_surf = pygame.Surface(glow.size, pygame.SRCALPHA)
    pygame.draw.rect(glow_surf, _rgba(color, int(50 + 90 * energy)), glow_surf.get_rect(), border_radius=pill_w)
    surface.blit(glow_surf, glow)
    pygame.draw.rect(surface, color, pill, border_radius=pill_w)


def _chin_traces() -> tuple[list[list[tuple[float, float]]], list[tuple[float, float]]]:
    """Two parallel 45-degree PCB elbows per side, tucked on the jaw/chin."""
    left = [
        [(-74.0, 74.0), (-74.0, 86.0), (-60.0, 100.0), (-60.0, 108.0)],
        [(-62.0, 80.0), (-62.0, 90.0), (-50.0, 102.0), (-50.0, 110.0)],
    ]
    traces = left + [[(-x, y) for x, y in path] for path in left]
    pads = [path[0] for path in traces] + [path[-1] for path in traces]
    return traces, pads


def _draw_trace(pygame, overlay, color, points, width: int) -> None:
    if len(points) < 2:
        return
    pygame.draw.lines(overlay, color, False, points, width)
    pygame.draw.aalines(overlay, color, False, points)
    joint = max(1, width // 2)
    for point in points[1:-1]:
        pygame.draw.circle(overlay, color, point, joint)


def _draw_circuit(pygame, surface, cx, cy, radius, scale) -> None:
    """Minimal symmetrical chin traces; cheeks stay smooth."""
    overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    ox, oy = _s(cx, scale), _s(cy, scale)
    traces, pads = _chin_traces()
    width = max(1, _s(1.5, scale))
    line = _rgba(CIRCUIT, 168)
    pad = _rgba(CIRCUIT_PAD, 188)
    for path in traces:
        pts = [(ox + _s(x, scale), oy + _s(y, scale)) for x, y in path]
        _draw_trace(pygame, overlay, line, pts, width)
    pad_r = max(2, _s(2.3, scale))
    for x, y in pads:
        px, py = ox + _s(x, scale), oy + _s(y, scale)
        pygame.draw.circle(overlay, pad, (px, py), pad_r)
        pygame.draw.circle(overlay, _rgba(CIRCUIT, 150), (px, py), max(1, pad_r - _s(1.1, scale)))

    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (ox, oy), _s(radius - 4, scale))
    overlay.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(overlay, (0, 0))


def _eye_metrics(pose: FacePose, *, inflate: float = 0.0) -> tuple[float, float, float, float, float]:
    open_amt = max(0.10, pose.eye_open * (1.0 - min(pose.blink, 0.94)))
    w = 38.0 * pose.eye_width + inflate
    h = 24.5 * open_amt + inflate * 0.5
    gx = pose.glance_x * 5.0
    gy = pose.glance_y * 4.0
    return w, h, gx, gy, _clamp(pose.lid)


def _eye_contour(cx, cy, side, pose: FacePose, scale, *, inflate: float = 0.0) -> list[tuple[int, int]]:
    """Sleek visor lens: slanted half-lid on top, curved bowl on the bottom."""
    w, h, gx, gy, lid = _eye_metrics(pose, inflate=inflate)
    lid_drop = h * (0.28 + 0.50 * lid)
    steps = 22
    pts: list[tuple[int, int]] = []

    def add(x: float, y: float) -> None:
        pts.append((_s(cx + x + gx, scale), _s(cy + y + gy, scale)))

    for i in range(steps + 1):
        u = i / steps
        x = -w + 2.0 * w * u
        inner = u if side < 0 else (1.0 - u)
        y = -h * 0.70 + lid_drop * inner
        # Soften the outer and inner top corners without boxing the lens.
        if u < 0.10:
            y += ((0.10 - u) / 0.10) * h * 0.16
        elif u > 0.90:
            y += ((u - 0.90) / 0.10) * h * 0.12
        add(x, y)

    for i in range(1, steps + 1):
        u = i / steps
        x = w - 2.0 * w * u
        nx = x / max(w, 1e-3)
        bowl = math.sqrt(max(0.0, 1.0 - nx * nx))
        y = h * (0.18 + 0.74 * bowl)
        add(x, y)
    return pts


def _draw_eye(pygame, gfx, surface, cx, cy, side, pose: FacePose, scale) -> None:
    outline = _eye_contour(cx, cy, side, pose, scale, inflate=2.6)
    _aa_polygon(pygame, gfx, surface, OUTLINE, outline)
    # Left-eye wink (side < 0) for companion task-complete.
    if pose.blink > 0.82 or (pose.wink > 0.5 and side < 0):
        lid = []
        w = 37.5 * pose.eye_width
        gx = pose.glance_x * 5.0
        gy = pose.glance_y * 4.0
        for i in range(16):
            u = i / 15
            x = cx - w + 2.0 * w * u + gx
            y = cy + gy + math.sin(u * math.pi) * 2.4
            lid.append((_s(x, scale), _s(y, scale)))
        pygame.draw.lines(surface, OUTLINE, False, lid, max(2, _s(3.2, scale)))
        return

    pts = _eye_contour(cx, cy, side, pose, scale)
    _aa_polygon(pygame, gfx, surface, EYE, pts)

    # Diagonal glossy facet on the upper-left of each lens, clipped to the visor.
    minx = min(p[0] for p in pts)
    maxx = max(p[0] for p in pts)
    miny = min(p[1] for p in pts)
    maxy = max(p[1] for p in pts)
    ew = max(1, maxx - minx)
    eh = max(1, maxy - miny)
    shine = [
        (int(minx + ew * 0.14), int(miny + eh * 0.24)),
        (int(minx + ew * 0.46), int(miny + eh * 0.12)),
        (int(minx + ew * 0.30), int(miny + eh * 0.58)),
    ]
    gloss = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    _aa_polygon(pygame, gfx, gloss, _rgba(EYE_SHINE, 200), shine)
    lens = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    _aa_polygon(pygame, gfx, lens, (255, 255, 255, 255), pts)
    gloss.blit(lens, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(gloss, (0, 0))


def _draw_mouth(pygame, gfx, surface, cx, cy, pose: FacePose, scale) -> None:
    smirk = pose.smirk
    mouth = pose.mouth
    left = (cx - 34, cy + 3)
    right = (cx + 36, cy - 5 - smirk * 7)
    if mouth > 0.12:
        open_h = 6 + 16 * mouth
        oval = pygame.Rect(0, 0, _s(54 + 10 * mouth, scale), _s(open_h + 2, scale))
        oval.center = (_s(cx + 2, scale), _s(cy + 2 + mouth * 2, scale))
        pygame.draw.ellipse(surface, OUTLINE, oval.inflate(_s(5, scale), _s(5, scale)))
        pygame.draw.ellipse(surface, MOUTH_FILL, oval)
        # Keep the cheeky upturned corner even while talking.
        tick_x = cx + 24
        tick_y = cy - 2 - smirk * 5
        pygame.draw.arc(
            surface,
            OUTLINE,
            pygame.Rect(_s(tick_x - 8, scale), _s(tick_y - 8, scale), _s(16, scale), _s(14, scale)),
            0.1,
            1.4,
            max(2, _s(2.6, scale)),
        )
        return

    # Signature asymmetric smirk.
    points = []
    for i in range(18):
        u = i / 17
        x = left[0] + (right[0] - left[0]) * u
        y = left[1] + (right[1] - left[1]) * u + math.sin(u * math.pi) * (9 + smirk * 4)
        points.append((_s(x, scale), _s(y, scale)))
    pygame.draw.lines(surface, OUTLINE, False, points, max(3, _s(4.0, scale)))
    # Upturned corner tick.
    tip = points[-1]
    pygame.draw.line(
        surface,
        OUTLINE,
        tip,
        (tip[0] + _s(6, scale), tip[1] - _s(8 + smirk * 3, scale)),
        max(3, _s(3.6, scale)),
    )


def _draw_scene(
    pygame,
    gfx,
    surface,
    pose: FacePose,
    t: float,
    *,
    size: int,
    scale: int,
    circular: bool,
    transparent: bool,
) -> None:
    if transparent:
        surface.fill((0, 0, 0, 0))
    else:
        surface.fill(BG)

    cx = size / 2
    cy = size / 2
    float_y = pose.breath * 3.5 + pose.head_lift + pose.bounce * 0.35
    head_cy = cy - 10 + float_y
    head_r = 126

    if circular and not transparent:
        pygame.draw.circle(surface, BG, (_s(cx, scale), _s(cy, scale)), _s(size / 2 - 1, scale))

    # Listening / alert edge ring around the round panel.
    if pose.ring_energy > 0.05 and circular:
        ring_color = AMBER if pose.alert and pose.mode in {"idle", "alert", "timer"} else CYAN
        if pose.muted:
            ring_color = MUTED
        radius = _s(size / 2 - 10, scale)
        width = max(2, _s(3 + 3 * pose.ring_energy, scale))
        pygame.draw.circle(surface, ring_color, (_s(cx, scale), _s(cy, scale)), radius, width)

    bounce = pose.bounce
    _draw_headband(pygame, gfx, surface, cx, head_cy, scale, bounce)

    # Head with rim shading and bold outline.
    hx, hy = _s(cx, scale), _s(head_cy, scale)
    _aa_circle(pygame, gfx, surface, OUTLINE, (hx, hy), _s(head_r + 5, scale))
    _aa_circle(pygame, gfx, surface, HEAD_SHADE, (hx, hy + _s(3, scale)), _s(head_r, scale))
    _aa_circle(pygame, gfx, surface, HEAD, (hx, hy), _s(head_r - 1, scale))
    # Soft crown highlight.
    highlight = pygame.Surface((_s(120, scale), _s(46, scale)), pygame.SRCALPHA)
    pygame.draw.ellipse(highlight, _rgba(HEAD_RIM, 70), highlight.get_rect())
    surface.blit(highlight, highlight.get_rect(center=(hx - _s(10, scale), hy - _s(62, scale))))

    _draw_circuit(pygame, surface, cx, head_cy, head_r, scale)

    cup_w, cup_h = 58, 118
    left = pygame.Rect(0, 0, _s(cup_w, scale), _s(cup_h, scale))
    left.center = (_s(cx - head_r - 6, scale), _s(head_cy + 12 + bounce, scale))
    right = pygame.Rect(0, 0, _s(cup_w, scale), _s(cup_h, scale))
    right.center = (_s(cx + head_r + 6, scale), _s(head_cy + 12 + bounce, scale))
    _draw_earcup(pygame, gfx, surface, left, scale, side="left", pose=pose)
    _draw_earcup(pygame, gfx, surface, right, scale, side="right", pose=pose)

    eye_y = head_cy - 8
    _draw_eye(pygame, gfx, surface, cx - 46, eye_y, -1, pose, scale)
    _draw_eye(pygame, gfx, surface, cx + 46, eye_y, 1, pose, scale)
    _draw_mouth(pygame, gfx, surface, cx, head_cy + 48, pose, scale)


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
    """Draw one animation frame of the headset Grok Bot onto ``surface``."""
    pose = compute_pose(state, t)
    from pygame import gfxdraw as gfx
    scale = SUPERSAMPLE
    hi = pygame.Surface((size * scale, size * scale), pygame.SRCALPHA)
    _draw_scene(
        pygame,
        gfx,
        hi,
        pose,
        t,
        size=size,
        scale=scale,
        circular=circular,
        transparent=transparent,
    )
    lo = pygame.transform.smoothscale(hi, (size, size))
    if transparent:
        surface.fill((0, 0, 0, 0))
    else:
        surface.fill(BG)
    surface.blit(lo, (0, 0))

    fonts = fonts or {}
    font_time = fonts.get("time")
    font_date = fonts.get("date")
    font_small = fonts.get("small")
    cx = size // 2

    extra = getattr(state, "extra", None) or {}
    badge = extra.get("privacy_badge") if isinstance(extra, dict) else None
    if badge and font_small and pose.mode == "idle":
        mesh = str(badge) == "OFFLINE MESH"
        fg = AMBER if mesh else CYAN
        label_surf = font_small.render(str(badge), True, fg)
        rect = label_surf.get_rect(center=(cx, 36))
        pad = pygame.Rect(rect.x - 10, rect.y - 3, rect.w + 20, rect.h + 6)
        pygame.draw.rect(surface, (12, 18, 26), pad, border_radius=11)
        pygame.draw.rect(surface, fg, pad, width=1, border_radius=11)
        surface.blit(label_surf, rect)

    if show_clock and font_time and font_date and pose.mode == "idle" and not pose.muted:
        now = datetime.now()
        hour = now.strftime("%I").lstrip("0") or "12"
        time_surf = font_time.render(f"{hour}:{now.strftime('%M')}", True, ICE)
        date_surf = font_date.render(f"{now.strftime('%a')} {now.day} {now.strftime('%b')}", True, METAL_DIM)
        surface.blit(time_surf, time_surf.get_rect(center=(cx, size - 70)))
        surface.blit(date_surf, date_surf.get_rect(center=(cx, size - 46)))
    elif font_small and (pose.mode != "idle" or pose.muted or pose.alert):
        label = "Muted" if pose.muted else (
            "Alert" if pose.alert and pose.mode in {"idle", "alert"} else pose.mode.capitalize()
        )
        if pose.mode == "snarky" or (pose.mode == "speaking" and pose.persona == "snarky"):
            label = "Snarky"
        label_surf = font_small.render(label, True, METAL_DIM)
        surface.blit(label_surf, label_surf.get_rect(center=(cx, 42)))

    caption = str(getattr(state, "caption", "") or "").strip()
    mode_labels = {pose.mode, pose.mode.capitalize(), "Listening", "Thinking", "Speaking", "Snarky", "Alert"}
    if show_captions and caption and caption not in mode_labels and font_small and pose.mode != "idle":
        if len(caption) > 36:
            caption = caption[:33] + "..."
        cap = font_small.render(caption, True, ICE)
        surface.blit(cap, cap.get_rect(center=(cx, size - 48)))

    timer_label = getattr(state, "timer_label", None)
    if timer_label and font_small:
        pill = font_small.render(str(timer_label), True, (20, 14, 8))
        rect = pill.get_rect(center=(cx, size - 26))
        pad = pygame.Rect(rect.x - 12, rect.y - 5, rect.w + 24, rect.h + 10)
        pygame.draw.rect(surface, AMBER, pad, border_radius=12)
        surface.blit(pill, rect)

    if circular:
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        mask.fill((0, 0, 0, 0))
        pygame.draw.circle(mask, (255, 255, 255, 255), (cx, size // 2), size // 2 - 1)
        surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        if not transparent:
            corners = pygame.Surface((size, size), pygame.SRCALPHA)
            corners.fill((0, 0, 0, 255))
            pygame.draw.circle(corners, (0, 0, 0, 0), (cx, size // 2), size // 2 - 1)
            surface.blit(corners, (0, 0))

    return pose


def load_fonts(pygame, size: int = 480) -> dict[str, Any]:
    scale = size / 480.0
    return {
        "time": pygame.font.SysFont("DejaVu Sans", max(16, int(28 * scale)), bold=True),
        "date": pygame.font.SysFont("DejaVu Sans", max(12, int(16 * scale))),
        "small": pygame.font.SysFont("DejaVu Sans", max(12, int(16 * scale))),
    }
