from grok_spot.chime import synthesize_chime
from grok_spot.cli import build_parser
from grok_spot.config import load_config, normalize_voice
from grok_spot.ui import circle_mask_alpha
from grok_spot.wake import AlwaysOnWakeDetector, KeyboardWakeDetector, build_wake_detector


def test_cli_parser_flags() -> None:
    parser = build_parser()
    args = parser.parse_args(["--ptt", "--headless", "--persona", "jarvis", "--voice", "Leo"])
    assert args.ptt is True
    assert args.headless is True
    assert args.persona == "jarvis"
    assert args.voice == "Leo"
    demo = parser.parse_args(["--demo-settings"])
    assert demo.demo_settings is True


def test_config_defaults_and_voice_alias(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("persona:\n  preset: friendly\n", encoding="utf-8")
    cfg = load_config(cfg_file, load_env=False, overrides={"headless": True, "ptt": True})
    assert cfg.persona_name == "friendly"
    assert cfg.ui_enabled is False
    assert cfg.wake_mode == "keyboard"
    assert "model=grok-voice-latest" in cfg.realtime_url
    assert normalize_voice("Rex") == "rex"


def test_wake_backends_and_chime() -> None:
    always = build_wake_detector("always_on")
    assert isinstance(always, AlwaysOnWakeDetector)
    always.start()
    assert always.wait(timeout=0.01) is True
    keyboard = build_wake_detector("keyboard", ptt=True)
    assert isinstance(keyboard, KeyboardWakeDetector)
    samples = synthesize_chime(24000)
    assert samples.dtype.name == "int16"
    assert samples.size > 1000


def test_circular_mask_corners_are_transparent() -> None:
    mask = circle_mask_alpha(32)
    assert mask[0][0] == 0
    assert mask[16][16] == 255
