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
CIRCUIT = (92, 102, 116)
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


def _draw_circuit(pygame, surface, cx, cy, radius, scale) -> None:
    """Subtle cheek/chin traces clipped to the round head."""
    overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    ox, oy = _s(cx, scale), _s(cy, scale)
    traces = [
        [(-86, 28), (-70, 46), (-70, 74), (-52, 92), (-52, 112)],
        [(-78, 52), (-60, 52), (-60, 84), (-44, 100)],
        [(-70, 74), (-58, 74)],
        [(-36, 100), (-36, 118), (-18, 118)],
        [(-18, 108), (-18, 124)],
        [(86, 28), (70, 46), (70, 74), (52, 92), (52, 112)],
        [(78, 52), (60, 52), (60, 84), (44, 100)],
        [(70, 74), (58, 74)],
        [(36, 100), (36, 118), (18, 118)],
        [(18, 108), (18, 124)],
    ]
    nodes = [(-52, 92), (-44, 100), (-18, 118), (52, 92), (44, 100), (18, 118), (-70, 46), (70, 46), (-60, 84), (60, 84)]
    width = max(1, _s(2.0, scale))
    for path in traces:
        pts = [(ox + _s(x, scale), oy + _s(y, scale)) for x, y in path]
        pygame.draw.lines(overlay, _rgba(CIRCUIT, 210), False, pts, width)
    for x, y in nodes:
        pygame.draw.circle(overlay, _rgba(CIRCUIT, 235), (ox + _s(x, scale), oy + _s(y, scale)), max(2, _s(3.6, scale)), max(1, _s(1.6, scale)))

    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (ox, oy), _s(radius - 3, scale))
    overlay.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(overlay, (0, 0))


def _eye_polygon(cx, cy, side, pose: FacePose, scale) -> list[tuple[int, int]]:
    open_amt = max(0.08, pose.eye_open * (1.0 - pose.blink))
    w = 40 * pose.eye_width
    h = 22 * open_amt
    gx = pose.glance_x * 5
    gy = pose.glance_y * 4
    lid = pose.lid * 8 * open_amt
    # Rounded visor with a confident half-lid: inner corner sits lower.
    if side < 0:
        pts = [
            (cx - w + gx, cy - h * 0.55 + gy),
            (cx - w * 0.55 + gx, cy - h + lid * 0.2 + gy),
            (cx + w * 0.55 + gx, cy - h + lid + gy),
            (cx + w + gx, cy - h * 0.35 + lid * 0.7 + gy),
            (cx + w * 0.82 + gx, cy + h * 0.75 + gy),
            (cx + w * 0.2 + gx, cy + h + gy),
            (cx - w * 0.55 + gx, cy + h * 0.9 + gy),
            (cx - w + gx, cy + h * 0.25 + gy),
        ]
    else:
        pts = [
            (cx - w + gx, cy - h * 0.35 + lid * 0.7 + gy),
            (cx - w * 0.55 + gx, cy - h + lid + gy),
            (cx + w * 0.55 + gx, cy - h + lid * 0.2 + gy),
            (cx + w + gx, cy - h * 0.55 + gy),
            (cx + w + gx, cy + h * 0.25 + gy),
            (cx + w * 0.55 + gx, cy + h * 0.9 + gy),
            (cx - w * 0.2 + gx, cy + h + gy),
            (cx - w * 0.82 + gx, cy + h * 0.75 + gy),
        ]
    return [(_s(x, scale), _s(y, scale)) for x, y in pts]


def _draw_eye(pygame, gfx, surface, cx, cy, side, pose: FacePose, scale) -> None:
    pts = _eye_polygon(cx, cy, side, pose, scale)
    outline = []
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    for x, y in pts:
        outline.append((int(x + (x - mx) * 0.10), int(y + (y - my) * 0.14)))
    _aa_polygon(pygame, gfx, surface, OUTLINE, outline)
    if pose.blink > 0.82:
        pygame.draw.line(surface, OUTLINE, pts[0], pts[3], max(2, _s(3.4, scale)))
        return
    _aa_polygon(pygame, gfx, surface, EYE, pts)
    # Diagonal glossy reflection on the upper-left of each lens.
    shine = [
        (pts[0][0] + _s(8, scale), pts[0][1] + _s(5, scale)),
        (pts[0][0] + _s(26, scale), pts[0][1] + _s(2, scale)),
        (pts[0][0] + _s(16, scale), pts[0][1] + _s(14, scale)),
    ]
    _aa_polygon(pygame, gfx, surface, EYE_SHINE, shine)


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
    _draw_eye(pygame, gfx, surface, cx - 44, eye_y, -1, pose, scale)
    _draw_eye(pygame, gfx, surface, cx + 44, eye_y, 1, pose, scale)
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
