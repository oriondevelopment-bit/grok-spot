"""480x480 circular UI for Echo Spot and desktop preview."""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

logger = logging.getLogger("grok_spot.ui")

STATE_COLORS = {
    "idle": (90, 170, 160),
    "listening": (64, 196, 180),
    "thinking": (232, 176, 72),
    "speaking": (120, 156, 255),
    "timer": (232, 96, 96),
    "muted": (160, 160, 160),
}


@dataclass
class UIState:
    mode: str = "idle"
    caption: str = ""
    audio_level: float = 0.0
    muted: bool = False
    timer_label: str | None = None
    status: str = "idle"
    extra: dict = field(default_factory=dict)


def circle_mask_alpha(size: int) -> list[list[int]]:
    """Return a size x size alpha mask (255 inside the circle, 0 outside)."""
    radius = size / 2.0
    cx = cy = radius - 0.5
    mask: list[list[int]] = []
    for y in range(size):
        row = []
        for x in range(size):
            dx = x - cx
            dy = y - cy
            row.append(255 if (dx * dx + dy * dy) <= (radius - 1) ** 2 else 0)
        mask.append(row)
    return mask


class RoundUI:
    def __init__(
        self,
        size: int = 480,
        fps: int = 30,
        circular: bool = True,
        show_captions: bool = True,
        on_key: Callable[[str], None] | None = None,
    ):
        self.size = size
        self.fps = fps
        self.circular = circular
        self.show_captions = show_captions
        self.on_key = on_key
        self.state = UIState()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self.error: str | None = None

    def update(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self.state, key):
                    setattr(self.state, key, value)

    def snapshot(self) -> UIState:
        with self._lock:
            return UIState(
                mode=self.state.mode,
                caption=self.state.caption,
                audio_level=self.state.audio_level,
                muted=self.state.muted,
                timer_label=self.state.timer_label,
                status=self.state.status,
            )

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="grok-spot-ui", daemon=True)
        self._thread.start()
        self._started.wait(timeout=5)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            import pygame
        except ImportError as exc:
            self.error = f"pygame is required for the UI: {exc}"
            logger.error(self.error)
            self._started.set()
            return

        try:
            pygame.init()
            pygame.display.set_caption("grok-spot")
            screen = pygame.display.set_mode((self.size, self.size))
        except Exception as exc:  # noqa: BLE001
            self.error = f"unable to open display: {exc}"
            logger.error(self.error)
            self._started.set()
            return
        clock = pygame.time.Clock()
        font_time = pygame.font.SysFont("DejaVu Sans", 72, bold=True)
        font_date = pygame.font.SysFont("DejaVu Sans", 22)
        font_small = pygame.font.SysFont("DejaVu Sans", 18)
        mask = None
        if self.circular:
            mask = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
            pygame.draw.circle(mask, (255, 255, 255, 255), (self.size // 2, self.size // 2), self.size // 2 - 1)
        self._started.set()
        phase = 0.0

        while not self._stop.is_set():
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self._stop.set()
                elif event.type == pygame.KEYDOWN and self.on_key:
                    name = pygame.key.name(event.key)
                    self.on_key(name)

            state = self.snapshot()
            phase += 0.08
            self._draw(pygame, screen, state, font_time, font_date, font_small, phase)
            if mask is not None:
                framed = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
                framed.blit(screen, (0, 0))
                framed.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                screen.fill((0, 0, 0))
                screen.blit(framed, (0, 0))
            pygame.display.flip()
            clock.tick(self.fps)

        pygame.quit()

    def _draw(self, pygame, screen, state: UIState, font_time, font_date, font_small, phase: float) -> None:
        bg = (10, 12, 16)
        screen.fill(bg)
        cx = cy = self.size // 2
        color = STATE_COLORS.get("muted" if state.muted else state.mode, STATE_COLORS["idle"])

        if state.mode == "idle" and not state.muted:
            now = datetime.now()
            hour = now.strftime("%I").lstrip("0") or "12"
            time_text = f"{hour}:{now.strftime('%M')}"
            date_text = f"{now.strftime('%A, %B')} {now.day}"
            time_surf = font_time.render(time_text, True, (236, 240, 244))
            date_surf = font_date.render(date_text, True, (156, 166, 178))
            screen.blit(time_surf, time_surf.get_rect(center=(cx, cy - 18)))
            screen.blit(date_surf, date_surf.get_rect(center=(cx, cy + 42)))
            pygame.draw.circle(screen, color, (cx, self.size - 78), 6)
        else:
            level = max(0.08, min(1.0, state.audio_level))
            pulse = 0.5 + 0.5 * math.sin(phase)
            radius = int(78 + 36 * level + 8 * pulse)
            ring_width = 10
            pygame.draw.circle(screen, color, (cx, cy - 10), radius, ring_width)
            inner = int(radius * 0.42)
            glow = tuple(min(255, c + 30) for c in color)
            pygame.draw.circle(screen, glow, (cx, cy - 10), inner)
            label = "Muted" if state.muted else state.mode.capitalize()
            label_surf = font_date.render(label, True, (230, 234, 238))
            screen.blit(label_surf, label_surf.get_rect(center=(cx, cy + 92)))
            if self.show_captions and state.caption:
                caption = state.caption.strip()
                if len(caption) > 42:
                    caption = caption[:39] + "..."
                cap_surf = font_small.render(caption, True, (190, 198, 208))
                screen.blit(cap_surf, cap_surf.get_rect(center=(cx, cy + 124)))

        if state.timer_label:
            pill = font_small.render(state.timer_label, True, (20, 16, 12))
            rect = pill.get_rect(center=(cx, self.size - 48))
            pad = pygame.Rect(rect.x - 14, rect.y - 6, rect.w + 28, rect.h + 12)
            pygame.draw.rect(screen, STATE_COLORS["timer"], pad, border_radius=14)
            screen.blit(pill, rect)

        if state.status and state.mode != "idle":
            status_surf = font_small.render(state.status, True, (120, 128, 138))
            screen.blit(status_surf, status_surf.get_rect(center=(cx, 42)))


class HeadlessUI:
    def __init__(self) -> None:
        self.state = UIState()

    def update(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self.state, key):
                setattr(self.state, key, value)

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None
