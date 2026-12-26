from pathlib import Path

from grok_spot.memory import MemoryStore
from grok_spot.memory_md import apply_markdown, parse_markdown, render_markdown, viewer_lines


def test_sqlite_markdown_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "grok-spot.db"
    md = tmp_path / "MEMORY.md"
    store = MemoryStore(db, markdown_path=md, auto_sync=True)
    try:
        store.upsert_person("Jordan", notes="allergic to peanuts", relationship="roommate", nickname="Jo")
        store.remember_fact("Jordan takes oat milk", category="preference", person_name="Jordan")
        store.add_conversation_note("Asked for a pasta timer")
        text = store.export_markdown()
        assert md.is_file()
        assert "Jordan" in text
        assert "oat milk" in text
        assert "pasta timer" in text
        parsed = parse_markdown(text)
        assert parsed["people"][0]["name"] == "Jordan"
        assert any("oat milk" in f["content"] for f in parsed["facts"])
    finally:
        store.close()

    other = MemoryStore(tmp_path / "other.db", markdown_path=tmp_path / "other.md", auto_sync=False)
    try:
        result = apply_markdown(other, md.read_text(encoding="utf-8"))
        assert result["imported"]["people"] == 1
        assert other.find_person("Jo") is not None
        assert "oat milk" in other.prompt_summary()
        assert "People: Jordan" in "\n".join(viewer_lines(other))
    finally:
        other.close()


def test_user_can_edit_markdown_and_import(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "grok-spot.db", markdown_path=tmp_path / "MEMORY.md")
    try:
        store.upsert_person("Alex", notes="likes espresso")
        edited = render_markdown(store).replace("likes espresso", "likes espresso and jazz")
        edited = edited.replace(
            "## Notes",
            "- [household] trash day is Tuesday\n\n## Notes",
        )
        store.import_markdown(edited)
        people = store.list_people()
        assert "jazz" in (people[0].notes or "")
        facts = store.top_facts(20)
        assert any("trash day" in fact.content for fact in facts)
    finally:
        store.close()
