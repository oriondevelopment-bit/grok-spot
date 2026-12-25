import os

import pytest

from grok_spot.bot_face import DEMO_SEQUENCE, blink_amount, compute_pose
from grok_spot.cli import build_parser
from grok_spot.ui import UIState, demo_state_at, render_frame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

pygame = pytest.importorskip("pygame")


STATES = [
    UIState(mode="idle", persona="snarky"),
    UIState(mode="listening", persona="snarky", audio_level=0.7),
    UIState(mode="thinking", persona="snarky"),
    UIState(mode="speaking", persona="friendly", audio_level=0.8),
    UIState(mode="speaking", persona="snarky", audio_level=0.8),
    UIState(mode="alert", persona="snarky", alert=True, timer_label="Tea"),
    UIState(mode="idle", persona="snarky", muted=True),
]


def test_demo_ui_cli_flag() -> None:
    args = build_parser().parse_args(["--demo-ui"])
    assert args.demo_ui is True


def test_blink_and_pose_vary_by_state() -> None:
    assert 0.0 <= blink_amount(0.2) <= 1.0
    idle = compute_pose(UIState(mode="idle"), 0.4)
    listening = compute_pose(UIState(mode="listening", audio_level=0.9), 0.4)
    thinking = compute_pose(UIState(mode="thinking"), 0.4)
    speaking = compute_pose(UIState(mode="speaking", persona="snarky", audio_level=0.8), 0.4)
    assert listening.eye_open > idle.eye_open
    assert thinking.eye_open < idle.eye_open
    assert speaking.mouth > idle.mouth
    assert speaking.smirk > 0
    assert listening.ring_energy > idle.ring_energy


@pytest.mark.parametrize("state", STATES)
def test_headless_render_all_states(state: UIState) -> None:
    surface = render_frame(state, 1.25, size=480, dummy=True)
    assert surface.get_width() == 480
    assert surface.get_height() == 480
    # The circular face should paint non-background pixels near the visor.
    color = surface.get_at((240, 210))
    assert color[3] > 0
    assert tuple(color[:3]) != (0, 0, 0)


def test_transparent_logo_corners() -> None:
    surface = render_frame(UIState(mode="idle"), 0.4, transparent=True, dummy=True)
    assert surface.get_at((0, 0))[3] == 0
    assert surface.get_at((240, 240))[3] > 0


def test_demo_timeline_cycles_showcase_states() -> None:
    names = [name for name, _ in DEMO_SEQUENCE]
    assert names == ["idle", "listening", "thinking", "speaking", "snarky"]
    assert demo_state_at(0.1).mode == "idle"
    assert demo_state_at(3.0).mode == "listening"
    speaking = demo_state_at(8.0)
    assert speaking.mode == "speaking"
