"""Two-way SQLite <-> Markdown household memory.

``grok-spot.db`` stays the runtime store. ``MEMORY.md`` beside it is the
human-readable, editable, exportable twin. Neither format invents a new
schema — people, facts, and conversation notes round-trip.
"""

from __future__ import annotations

import re
from typing import Any

from grok_spot.memory import MemoryStore, utcnow, _json_dump, _json_load

BEGIN_MARK = "<!-- grok-spot-memory -->"
END_MARK = "<!-- /grok-spot-memory -->"

_PERSON_FIELD = re.compile(r"^(nickname|relationship|notes|preferences|aliases|last_seen|id)\s*:\s*(.*)$", re.I)
_FACT_LINE = re.compile(
    r"^-+\s*(?:\[(?P<meta>[^\]]*)\]\s*)?(?P<content>.+?)(?:\s*<!--\s*id:(?P<id>\d+)\s*-->)?\s*$"
)
_NOTE_LINE = re.compile(
    r"^-+\s*(?:(?P<ts>\d{4}-\d{2}-\d{2}T[^\s]+)\s*:\s*)?(?P<summary>.+?)(?:\s*<!--\s*id:(?P<id>\d+)\s*-->)?\s*$"
)


def _pref_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return _json_dump(value)


def render_markdown(store: MemoryStore) -> str:
    people = store.list_people()
    facts = store.top_facts(limit=500)
    notes = store.list_conversation_notes(limit=200)
    people_by_id = {person.id: person.name for person in people}
    lines = [
        "# Grok Spot Memory",
        "",
        BEGIN_MARK,
        f"_Last synced: {utcnow()}_",
        "",
        "Edit this file and save. grok-spot will fold changes back into `grok-spot.db`.",
        "Do not put API keys here.",
        "",
        "## People",
        "",
    ]
    if not people:
        lines.append("_No people stored yet._")
        lines.append("")
    for person in people:
        lines.append(f"### {person.name}")
        lines.append(f"id: {person.id}")
        if person.nickname:
            lines.append(f"nickname: {person.nickname}")
        if person.aliases:
            lines.append("aliases: " + ", ".join(person.aliases))
        if person.relationship:
            lines.append(f"relationship: {person.relationship}")
        if person.notes:
            lines.append(f"notes: {person.notes}")
        if person.preferences:
            lines.append(f"preferences: {_pref_text(person.preferences)}")
        if person.last_seen:
            lines.append(f"last_seen: {person.last_seen}")
        lines.append("")
    lines.append("## Facts")
    lines.append("")
    if not facts:
        lines.append("_No facts stored yet._")
        lines.append("")
    for fact in facts:
        meta: list[str] = []
        if fact.category:
            meta.append(str(fact.category))
        if fact.subject_person_id and fact.subject_person_id in people_by_id:
            meta.append(people_by_id[fact.subject_person_id])
        prefix = f"[{'/'.join(meta)}] " if meta else ""
        lines.append(f"- {prefix}{fact.content}  <!-- id:{fact.id} -->")
    if facts:
        lines.append("")
    lines.append("## Notes")
    lines.append("")
    if not notes:
        lines.append("_No conversation notes yet._")
        lines.append("")
    for note in notes:
        lines.append(f"- {note['created_at']}: {note['summary']}  <!-- id:{note['id']} -->")
    if notes:
        lines.append("")
    lines.append(END_MARK)
    lines.append("")
    return "\n".join(lines)


def _parse_people(section: str) -> list[dict[str, Any]]:
    people: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in section.splitlines():
        line = raw.rstrip()
        if line.startswith("### "):
            if current and current.get("name"):
                people.append(current)
            current = {"name": line[4:].strip()}
            continue
        if current is None:
            continue
        match = _PERSON_FIELD.match(line.strip())
        if not match:
            continue
        key = match.group(1).lower()
        value = match.group(2).strip()
        if key == "id" and value.isdigit():
            current["id"] = int(value)
        elif key == "aliases":
            current["aliases"] = [part.strip() for part in value.split(",") if part.strip()]
        elif key == "preferences":
            current["preferences"] = _json_load(value) if value.startswith("{") or value.startswith("[") else value
        else:
            current[key] = value or None
    if current and current.get("name"):
        people.append(current)
    return people


def _parse_facts(section: str) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line.startswith("-"):
            continue
        if line.startswith("_") or "No facts" in line:
            continue
        match = _FACT_LINE.match(line)
        if not match:
            continue
        content = match.group("content").strip()
        meta = (match.group("meta") or "").strip()
        fact_id = match.group("id")
        category = None
        person_name = None
        if meta:
            parts = [part.strip() for part in re.split(r"[|/]", meta) if part.strip()]
            if parts:
                category = parts[0]
            if len(parts) > 1:
                person_name = parts[1]
        item: dict[str, Any] = {"content": content, "category": category, "person_name": person_name}
        if fact_id:
            item["id"] = int(fact_id)
        facts.append(item)
    return facts


def _parse_notes(section: str) -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line.startswith("-"):
            continue
        match = _NOTE_LINE.match(line)
        if not match:
            continue
        summary = match.group("summary").strip()
        if not summary or summary.startswith("_"):
            continue
        item: dict[str, Any] = {"summary": summary, "created_at": match.group("ts")}
        if match.group("id"):
            item["id"] = int(match.group("id"))
        notes.append(item)
    return notes


def _section(text: str, heading: str) -> str:
    pattern = re.compile(rf"^## {re.escape(heading)}\s*$", re.I | re.M)
    match = pattern.search(text)
    if not match:
        return ""
    start = match.end()
    nxt = re.search(r"^## ", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    return text[start:end]


def parse_markdown(text: str) -> dict[str, list[dict[str, Any]]]:
    body = text
    if BEGIN_MARK in body and END_MARK in body:
        body = body.split(BEGIN_MARK, 1)[1].rsplit(END_MARK, 1)[0]
    return {
        "people": _parse_people(_section(body, "People")),
        "facts": _parse_facts(_section(body, "Facts")),
        "notes": _parse_notes(_section(body, "Notes")),
    }


def apply_markdown(store: MemoryStore, text: str, *, replace: bool = False) -> dict[str, Any]:
    parsed = parse_markdown(text)
    prev_sync = getattr(store, "auto_sync", False)
    store.auto_sync = False
    try:
        return _apply_markdown(store, parsed, replace=replace)
    finally:
        store.auto_sync = prev_sync


def _apply_markdown(store: MemoryStore, parsed: dict[str, list[dict[str, Any]]], *, replace: bool) -> dict[str, Any]:
    if replace:
        store._conn.execute("DELETE FROM conversation_notes")
        store._conn.execute("DELETE FROM facts")
        store._conn.execute("DELETE FROM people")
        store._conn.commit()
    imported = {"people": 0, "facts": 0, "notes": 0}
    for person in parsed["people"]:
        store.upsert_person(
            person["name"],
            notes=person.get("notes"),
            preferences=person.get("preferences"),
            nickname=person.get("nickname"),
            aliases=person.get("aliases"),
            relationship=person.get("relationship"),
        )
        imported["people"] += 1
    for fact in parsed["facts"]:
        existing = store.get_fact(int(fact["id"])) if fact.get("id") else None
        if existing:
            store._conn.execute(
                "UPDATE facts SET content = ?, category = ?, updated_at = ? WHERE id = ?",
                (fact["content"], fact.get("category"), utcnow(), existing.id),
            )
            store._conn.commit()
        else:
            store.remember_fact(
                fact["content"],
                category=fact.get("category"),
                person_name=fact.get("person_name"),
            )
        imported["facts"] += 1
    for note in parsed["notes"]:
        if note.get("id") and store._conn.execute(
            "SELECT id FROM conversation_notes WHERE id = ?", (note["id"],)
        ).fetchone():
            store._conn.execute(
                "UPDATE conversation_notes SET summary = ? WHERE id = ?",
                (note["summary"], note["id"]),
            )
            store._conn.commit()
        else:
            store.add_conversation_note(note["summary"])
        imported["notes"] += 1
    return {"ok": True, "imported": imported, "replace": replace}


def viewer_lines(store: MemoryStore, *, limit: int = 8) -> list[str]:
    """Short lines for the 480x480 memory panel."""
    people = store.list_people()
    facts = store.top_facts(limit=limit)
    lines: list[str] = []
    if people:
        names = ", ".join(person.name for person in people[:4])
        lines.append(f"People: {names}")
    for fact in facts[: max(1, limit - len(lines))]:
        text = fact.content
        if len(text) > 42:
            text = text[:39] + "..."
        lines.append(text)
    if not lines:
        lines.append("Memory is empty")
        lines.append("Ask Grok to remember")
    return lines[:limit]
