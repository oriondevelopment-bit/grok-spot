from pathlib import Path

from grok_spot.cli import build_parser
from grok_spot.installer.device import DeviceAdapter
from grok_spot.installer.plan import FORBIDDEN_FLASH, InstallAnswers, build_plan, dry_run
from grok_spot.persona import list_personas, load_persona
from grok_spot.splash import render_splash_bgra, render_splash_pixels


def test_installer_dry_run_writes_outside_secrets_policy(tmp_path: Path) -> None:
    answers = InstallAnswers(
        wifi_ssid="TestNet",
        wifi_psk="super-secret-psk",
        api_key="xai-secret-key",
        voice="Eve",
        persona="helpful",
        language="Spanish",
    )
    plan = dry_run(answers, work_dir=tmp_path)
    assert plan.dry_run is True
    secrets = Path(plan.secrets_path).read_text(encoding="utf-8")
    assert "xai-secret-key" in secrets
    config = Path(plan.config_path).read_text(encoding="utf-8")
    assert "xai-secret-key" not in config
    assert "super-secret-psk" not in config
    assert "Eve" in config
    wifi = (Path(plan.work_dir) / "wpa_supplicant.conf").read_text(encoding="utf-8")
    assert "TestNet" in wifi
    adapter = DeviceAdapter(dry_run=True)
    flashed = adapter.flash("preloader", tmp_path / "x.img")
    assert flashed["ok"] is False
    assert "preloader" in FORBIDDEN_FLASH
    info = adapter.detect()
    assert info.present is False


def test_installer_rejects_unknown_voice() -> None:
    try:
        build_plan(InstallAnswers(voice="NotAVoice"), write_files=False)
    except ValueError as exc:
        assert "Unknown voice" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_splash_is_round_and_branded() -> None:
    pixels = render_splash_pixels()
    assert len(pixels) == 480
    assert pixels[0][0] == (0, 0, 0)
    assert pixels[240][240] != (0, 0, 0)
    raw = render_splash_bgra()
    assert len(raw) == 480 * 480 * 4


def test_new_personas_and_cli_flags() -> None:
    names = list_personas()
    for item in ("helpful", "concise", "pirate"):
        assert item in names
        load_persona(item)
    parser = build_parser()
    assert parser.parse_args(["--demo-settings"]).demo_settings
    assert parser.parse_args(["--demo-usage"]).demo_usage
    assert parser.parse_args(["--setup"]).setup


def test_boot_splash_runs_via_chroot_python3() -> None:
    root = Path(__file__).resolve().parents[1]
    rc_local = (root / "hardware" / "echo-spot" / "rc.local").read_text(encoding="utf-8")
    overlay = (root / "os" / "overlay" / "etc" / "local.d" / "grok-spot-splash.start").read_text(encoding="utf-8")
    for text in (rc_local, overlay):
        assert "chroot" in text
        assert "/data/alpine-grok" in text
        assert "/usr/bin/python3" in text
        assert "grok_spot.splash" in text
    # Host python3 is fallback only; the live TECHO5 host does not ship it.
    assert 'CHROOT_PY="$ROOT/usr/bin/python3"' in rc_local
    assert "elif command -v python3" in rc_local
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "NOIC-Survival LLC" in readme
    assert "not affiliated" in readme.lower()
    assert "noic-core" in readme.lower()
    assert "Amazon.com, Inc" in readme


def test_firmware_scaffold_exists() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "firmware/grok-spot-mini/src/main.cpp").is_file()
    assert (root / "firmware/grok-spot-mini/include/config.h.example").is_file()
    assert not (root / "firmware/grok-spot-mini/include/config.h").exists()
    example = (root / "firmware/grok-spot-mini/include/config.h.example").read_text(encoding="utf-8")
    assert "your-wifi-password" in example
