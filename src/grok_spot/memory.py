"""SQLite household memory: people, facts, and conversation notes."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _json_dump(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _json_load(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


@dataclass
class Person:
    id: int
    name: str
    nickname: str | None
    aliases: list[str]
    relationship: str | None
    notes: str | None
    preferences: Any
    last_seen: str | None

    def matches(self, query: str) -> bool:
        needle = query.strip().lower()
        haystacks = [self.name, self.nickname or "", *self.aliases]
        return any(needle == item.lower() or needle in item.lower() for item in haystacks if item)


@dataclass
class Fact:
    id: int
    key: str | None
    category: str | None
    subject_person_id: int | None
    content: str
    created_at: str
    updated_at: str


class MemoryStore:
    def __init__(
        self,
        db_path: str | Path,
        *,
        markdown_path: str | Path | None = None,
        auto_sync: bool = True,
    ):
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if markdown_path is not None:
            self.markdown_path = Path(markdown_path)
        elif str(self.db_path) != ":memory:":
            self.markdown_path = self.db_path.with_name("MEMORY.md")
        else:
            self.markdown_path = None
        self.auto_sync = auto_sync
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()
        self._maybe_import_markdown()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                nickname TEXT,
                aliases TEXT,
                relationship TEXT,
                notes TEXT,
                preferences TEXT,
                last_seen TEXT
            );
            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT,
                category TEXT,
                subject_person_id INTEGER,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(subject_person_id) REFERENCES people(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS conversation_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_facts_category ON facts(category);
            CREATE INDEX IF NOT EXISTS idx_facts_person ON facts(subject_person_id);
            """
        )
        self._conn.commit()

    def _commit(self) -> None:
        self._conn.commit()
        if self.auto_sync:
            self.export_markdown()

    def _maybe_import_markdown(self) -> None:
        path = self.markdown_path
        if path is None or not path.is_file():
            return
        db = self.db_path
        try:
            md_mtime = path.stat().st_mtime
            db_mtime = db.stat().st_mtime if str(db) != ":memory:" and db.is_file() else 0.0
        except OSError:
            return
        if md_mtime <= db_mtime + 0.05:
            return
        from grok_spot.memory_md import apply_markdown

        apply_markdown(self, path.read_text(encoding="utf-8"))

    def export_markdown(self) -> str:
        from grok_spot.memory_md import render_markdown

        text = render_markdown(self)
        path = self.markdown_path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return text

    def import_markdown(self, text: str | None = None, *, replace: bool = False) -> dict[str, Any]:
        from grok_spot.memory_md import apply_markdown

        if text is None:
            if self.markdown_path is None or not self.markdown_path.is_file():
                return {"ok": False, "error": "MEMORY.md is missing"}
            text = self.markdown_path.read_text(encoding="utf-8")
        result = apply_markdown(self, text, replace=replace)
        self.export_markdown()
        return result

    def _person_from_row(self, row: sqlite3.Row) -> Person:
        aliases = _json_load(row["aliases"]) or []
        if isinstance(aliases, str):
            aliases = [aliases]
        return Person(
            id=row["id"],
            name=row["name"],
            nickname=row["nickname"],
            aliases=list(aliases),
            relationship=row["relationship"],
            notes=row["notes"],
            preferences=_json_load(row["preferences"]),
            last_seen=row["last_seen"],
        )

    def _fact_from_row(self, row: sqlite3.Row) -> Fact:
        return Fact(
            id=row["id"],
            key=row["key"],
            category=row["category"],
            subject_person_id=row["subject_person_id"],
            content=row["content"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def find_person(self, name: str | None) -> Person | None:
        if not name:
            return None
        needle = name.strip()
        row = self._conn.execute(
            "SELECT * FROM people WHERE lower(name) = lower(?) OR lower(ifnull(nickname, '')) = lower(?)",
            (needle, needle),
        ).fetchone()
        if row:
            return self._person_from_row(row)
        for person in self.list_people():
            if person.matches(needle):
                return person
        return None

    def upsert_person(
        self,
        name: str,
        notes: str | None = None,
        preferences: Any = None,
        nickname: str | None = None,
        aliases: Iterable[str] | None = None,
        relationship: str | None = None,
    ) -> dict[str, Any]:
        existing = self.find_person(name)
        now = utcnow()
        alias_list = list(aliases) if aliases is not None else (existing.aliases if existing else [])
        if existing:
            self._conn.execute(
                """
                UPDATE people
                SET nickname = COALESCE(?, nickname),
                    aliases = ?,
                    relationship = COALESCE(?, relationship),
                    notes = COALESCE(?, notes),
                    preferences = COALESCE(?, preferences),
                    last_seen = ?
                WHERE id = ?
                """,
                (
                    nickname,
                    _json_dump(alias_list),
                    relationship,
                    notes,
                    _json_dump(preferences) if preferences is not None else None,
                    now,
                    existing.id,
                ),
            )
            person_id = existing.id
        else:
            cursor = self._conn.execute(
                """
                INSERT INTO people (name, nickname, aliases, relationship, notes, preferences, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name.strip(),
                    nickname,
                    _json_dump(alias_list),
                    relationship,
                    notes,
                    _json_dump(preferences) if preferences is not None else None,
                    now,
                ),
            )
            person_id = int(cursor.lastrowid)
        self._commit()
        person = self.get_person(person_id)
        assert person is not None
        return self._person_dict(person)

    def get_person(self, person_id: int) -> Person | None:
        row = self._conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
        return self._person_from_row(row) if row else None

    def list_people(self) -> list[Person]:
        rows = self._conn.execute("SELECT * FROM people ORDER BY name COLLATE NOCASE").fetchall()
        return [self._person_from_row(row) for row in rows]

    def touch_person(self, name: str) -> None:
        person = self.find_person(name)
        if person:
            self._conn.execute("UPDATE people SET last_seen = ? WHERE id = ?", (utcnow(), person.id))
            self._commit()

    def remember_fact(
        self,
        content: str,
        category: str | None = None,
        person_name: str | None = None,
        key: str | None = None,
    ) -> dict[str, Any]:
        person = self.find_person(person_name) if person_name else None
        if person_name and person is None:
            created = self.upsert_person(person_name, notes=None)
            person = self.get_person(int(created["id"]))
        now = utcnow()
        cursor = self._conn.execute(
            """
            INSERT INTO facts (key, category, subject_person_id, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (key, category, person.id if person else None, content.strip(), now, now),
        )
        self._commit()
        fact = self.get_fact(int(cursor.lastrowid))
        assert fact is not None
        return self._fact_dict(fact)

    def get_fact(self, fact_id: int) -> Fact | None:
        row = self._conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
        return self._fact_from_row(row) if row else None

    def recall_memory(self, query: str, person_name: str | None = None, limit: int = 8) -> dict[str, Any]:
        person = self.find_person(person_name) if person_name else None
        tokens = [token for token in query.lower().split() if token]
        clauses = ["1=1"]
        params: list[Any] = []
        if person:
            clauses.append("subject_person_id = ?")
            params.append(person.id)
        if tokens:
            like_parts = []
            for token in tokens:
                like_parts.append("(lower(content) LIKE ? OR lower(ifnull(category, '')) LIKE ? OR lower(ifnull(key, '')) LIKE ?)")
                wildcard = f"%{token}%"
                params.extend([wildcard, wildcard, wildcard])
            clauses.append("(" + " OR ".join(like_parts) + ")")
        sql = f"SELECT * FROM facts WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        facts = [self._fact_dict(self._fact_from_row(row)) for row in self._conn.execute(sql, params)]

        people_hits = []
        if query:
            for candidate in self.list_people():
                blob = " ".join(
                    filter(
                        None,
                        [
                            candidate.name,
                            candidate.nickname,
                            candidate.relationship,
                            candidate.notes,
                            _json_dump(candidate.preferences),
                            " ".join(candidate.aliases),
                        ],
                    )
                ).lower()
                if any(token in blob for token in tokens) or (person and candidate.id == person.id):
                    people_hits.append(self._person_dict(candidate))
        elif person:
            people_hits.append(self._person_dict(person))

        notes = []
        if tokens:
            for row in self._conn.execute(
                "SELECT * FROM conversation_notes ORDER BY created_at DESC LIMIT 20"
            ):
                summary = row["summary"]
                if any(token in summary.lower() for token in tokens):
                    notes.append({"id": row["id"], "summary": summary, "created_at": row["created_at"]})
        return {"query": query, "people": people_hits[:limit], "facts": facts, "notes": notes[:limit]}

    def forget_fact(self, fact_id_or_query: str | int) -> dict[str, Any]:
        raw = str(fact_id_or_query).strip()
        deleted: list[dict[str, Any]] = []
        if raw.isdigit():
            fact = self.get_fact(int(raw))
            if fact:
                self._conn.execute("DELETE FROM facts WHERE id = ?", (fact.id,))
                deleted.append(self._fact_dict(fact))
        else:
            matches = self.recall_memory(raw, limit=20)["facts"]
            for item in matches:
                self._conn.execute("DELETE FROM facts WHERE id = ?", (item["id"],))
                deleted.append(item)
        self._commit()
        return {"deleted": deleted, "count": len(deleted)}

    def add_conversation_note(self, summary: str) -> dict[str, Any]:
        now = utcnow()
        cursor = self._conn.execute(
            "INSERT INTO conversation_notes (summary, created_at) VALUES (?, ?)",
            (summary.strip(), now),
        )
        self._commit()
        return {"id": int(cursor.lastrowid), "summary": summary.strip(), "created_at": now}

    def list_conversation_notes(self, limit: int = 8) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM conversation_notes ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"id": row["id"], "summary": row["summary"], "created_at": row["created_at"]} for row in rows]

    def top_facts(self, limit: int = 16) -> list[Fact]:
        rows = self._conn.execute(
            "SELECT * FROM facts ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._fact_from_row(row) for row in rows]

    def prompt_summary(
        self,
        max_people: int = 12,
        max_facts: int = 16,
        max_notes: int = 4,
    ) -> str:
        people = self.list_people()[:max_people]
        facts = self.top_facts(max_facts)
        notes = self.list_conversation_notes(max_notes)
        if not people and not facts and not notes:
            return "Household memory is empty. Ask names and preferences when it feels natural, then store them."

        lines = ["Household memory (compact):"]
        if people:
            lines.append("People:")
            for person in people:
                bits = [person.name]
                if person.nickname:
                    bits.append(f"aka {person.nickname}")
                if person.relationship:
                    bits.append(person.relationship)
                if person.notes:
                    bits.append(person.notes)
                if person.preferences:
                    bits.append(f"prefs={_json_dump(person.preferences)}")
                lines.append("- " + "; ".join(bits))
        if facts:
            lines.append("Facts:")
            people_by_id = {person.id: person.name for person in self.list_people()}
            for fact in facts:
                prefix = []
                if fact.category:
                    prefix.append(fact.category)
                if fact.subject_person_id and fact.subject_person_id in people_by_id:
                    prefix.append(people_by_id[fact.subject_person_id])
                label = f"[{'/'.join(prefix)}] " if prefix else ""
                lines.append(f"- #{fact.id} {label}{fact.content}")
        if notes:
            lines.append("Recent sessions:")
            for note in notes:
                lines.append(f"- {note['summary']}")
        return "\n".join(lines)

    def _person_dict(self, person: Person) -> dict[str, Any]:
        return {
            "id": person.id,
            "name": person.name,
            "nickname": person.nickname,
            "aliases": person.aliases,
            "relationship": person.relationship,
            "notes": person.notes,
            "preferences": person.preferences,
            "last_seen": person.last_seen,
        }

    def _fact_dict(self, fact: Fact) -> dict[str, Any]:
        return {
            "id": fact.id,
            "key": fact.key,
            "category": fact.category,
            "subject_person_id": fact.subject_person_id,
            "content": fact.content,
            "created_at": fact.created_at,
            "updated_at": fact.updated_at,
        }
