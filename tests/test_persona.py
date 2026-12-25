from grok_spot.persona import build_system_prompt, list_personas, load_persona, resolve_voice


def test_builtin_personas_load() -> None:
    names = list_personas()
    assert "snarky" in names
    assert "jarvis" in names
    assert "friendly" in names
    snarky = load_persona("snarky")
    assert snarky.default_voice
    assert "sarcastic" in snarky.instructions.lower() or "witty" in snarky.instructions.lower()
    jarvis = load_persona("jarvis")
    assert "butler" in jarvis.instructions.lower() or "british" in jarvis.instructions.lower()
    friendly = load_persona("friendly")
    assert "warm" in friendly.instructions.lower()


def test_system_prompt_includes_memory_and_custom_override() -> None:
    persona = load_persona("snarky")
    prompt = build_system_prompt(
        persona,
        "People:\n- Alex; likes espresso",
        tool_names=["remember_fact", "set_timer"],
    )
    assert "Alex" in prompt
    assert "remember_fact" in prompt
    custom = build_system_prompt(
        persona,
        "Household memory is empty.",
        custom_instructions="You are a quiet night-shift aide.",
    )
    assert "night-shift aide" in custom
    assert "witty" not in custom.lower()


def test_voice_resolution() -> None:
    persona = load_persona("jarvis")
    assert resolve_voice(persona, None) == "leo"
    assert resolve_voice(persona, "Ara") == "ara"
