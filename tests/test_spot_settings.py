from pathlib import Path

from grok_spot.spot_settings import (
    MAIN_HITS,
    apply_action,
    hit_test,
    persist_settings,
    settings_from_config,
    voice_for_gender,
)


def test_live_main_hitboxes_locked() -> None:
    assert MAIN_HITS["vol_down"] == (68, 128, 166, 184)
    assert MAIN_HITS["vol_up"] == (314, 128, 412, 184)
    assert MAIN_HITS["mute"] == (66, 196, 232, 250)
    assert MAIN_HITS["persona"] == (246, 196, 414, 250)
    assert MAIN_HITS["voice"] == (66, 262, 232, 316)
    assert MAIN_HITS["language"] == (246, 262, 414, 316)
    assert MAIN_HITS["back"] == (0, 336, 479, 479)
    assert hit_test("main", 100, 150) == "vol_down"
    assert hit_test("main", 360, 150) == "vol_up"
    assert hit_test("main", 100, 220) == "mute"
    assert hit_test("main", 300, 220) == "persona"
    assert hit_test("main", 100, 280) == "voice"
    assert hit_test("main", 300, 280) == "language"
    assert hit_test("main", 240, 400) == "back"
    assert hit_test("main", 240, 40) == "more"


def test_more_page_toggles_and_gender() -> None:
    from grok_spot.spot_settings import SettingsState

    state = SettingsState()
    apply_action(state, "more")
    assert state.page == "more"
    apply_action(state, "ha")
    assert state.smarthome_enabled is False
    apply_action(state, "voice_m")
    assert state.voice == "Rex"
    assert voice_for_gender("F") == "Ara"
    assert voice_for_gender("N") == "Sal"


def test_persist_settings_strips_secrets(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("api_key: should-go\nvoice:\n  name: Ara\n", encoding="utf-8")
    persist_settings(path, voice="Leo", persona="jarvis", language="French")
    text = path.read_text(encoding="utf-8")
    assert "Leo" in text
    assert "jarvis" in text
    assert "French" in text
    assert "should-go" not in text
    assert "XAI" not in text.upper()
    loaded = settings_from_config(
        __import__("yaml").safe_load(text),
        wifi_label="192.168.1.8",
    )
    assert loaded.voice == "Leo"
    assert loaded.language == "French"
