from grok_spot.memory import MemoryStore


def test_people_crud_and_aliases(memory: MemoryStore) -> None:
    created = memory.upsert_person("Alex Rivera", notes="likes espresso", preferences="oat milk")
    assert created["name"] == "Alex Rivera"
    memory.upsert_person("Alex Rivera", notes="likes espresso and jazz", nickname="Al")
    people = memory.list_people()
    assert len(people) == 1
    assert people[0].nickname == "Al"
    assert people[0].notes == "likes espresso and jazz"
    found = memory.find_person("Al")
    assert found is not None
    assert found.name == "Alex Rivera"


def test_facts_crud_search_and_forget(memory: MemoryStore) -> None:
    memory.upsert_person("Sam", notes="night owl")
    fact = memory.remember_fact("Sam drinks tea at 10pm", category="preference", person_name="Sam")
    assert fact["id"] >= 1
    recalled = memory.recall_memory("tea", person_name="Sam")
    assert recalled["facts"]
    assert "tea" in recalled["facts"][0]["content"]
    forgotten = memory.forget_fact(fact["id"])
    assert forgotten["count"] == 1
    assert memory.recall_memory("tea")["facts"] == []


def test_forget_fact_by_query(memory: MemoryStore) -> None:
    memory.remember_fact("wifi password is on the fridge", category="household")
    memory.remember_fact("trash day is Tuesday", category="schedule")
    result = memory.forget_fact("wifi password")
    assert result["count"] == 1
    remaining = memory.recall_memory("trash")
    assert remaining["facts"]
    assert memory.recall_memory("wifi")["facts"] == []


def test_conversation_notes_and_prompt_injection(memory: MemoryStore) -> None:
    memory.upsert_person("Jordan", notes="allergic to peanuts", relationship="roommate")
    memory.remember_fact("Jordan takes oat milk", category="preference", person_name="Jordan")
    memory.add_conversation_note("Jordan asked for a 10 minute pasta timer")
    summary = memory.prompt_summary()
    assert "Jordan" in summary
    assert "peanuts" in summary
    assert "oat milk" in summary
    assert "pasta timer" in summary
    assert "Household memory" in summary


def test_empty_prompt_summary(tmp_path) -> None:
    store = MemoryStore(tmp_path / "empty.db")
    try:
        summary = store.prompt_summary()
        assert "empty" in summary.lower()
    finally:
        store.close()
