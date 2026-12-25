"""Local timers, reminders, todos, and a background scheduler."""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from grok_spot.memory import utcnow


def parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def local_now() -> datetime:
    return datetime.now().astimezone()


@dataclass
class Timer:
    id: int
    label: str | None
    duration_seconds: int
    fire_at: str
    status: str
    created_at: str


class TaskEngine:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS timers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT,
                    duration_seconds INTEGER NOT NULL,
                    fire_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    person_name TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def set_timer(self, duration_seconds: int, label: str | None = None, now: datetime | None = None) -> dict[str, Any]:
        seconds = int(duration_seconds)
        if seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        current = now or datetime.now(timezone.utc)
        fire_at = (current + timedelta(seconds=seconds)).replace(microsecond=0).isoformat()
        created = utcnow()
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT INTO timers (label, duration_seconds, fire_at, status, created_at)
                VALUES (?, ?, ?, 'active', ?)
                """,
                (label, seconds, fire_at, created),
            )
            self._conn.commit()
            timer_id = int(cursor.lastrowid)
        timer = self.get_timer(timer_id)
        assert timer is not None
        return timer

    def get_timer(self, timer_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
        return dict(row) if row else None

    def list_timers(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM timers"
        if not include_inactive:
            sql += " WHERE status = 'active'"
        sql += " ORDER BY fire_at ASC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        return [dict(row) for row in rows]

    def cancel_timer(self, timer_id_or_label: str | int) -> dict[str, Any]:
        raw = str(timer_id_or_label).strip()
        cancelled: list[dict[str, Any]] = []
        with self._lock:
            if raw.isdigit():
                row = self._conn.execute(
                    "SELECT * FROM timers WHERE id = ? AND status = 'active'",
                    (int(raw),),
                ).fetchone()
                rows = [row] if row else []
            else:
                rows = self._conn.execute(
                    "SELECT * FROM timers WHERE status = 'active' AND lower(ifnull(label, '')) = lower(?)",
                    (raw,),
                ).fetchall()
            for row in rows:
                self._conn.execute("UPDATE timers SET status = 'cancelled' WHERE id = ?", (row["id"],))
                cancelled.append(dict(row) | {"status": "cancelled"})
            self._conn.commit()
        return {"cancelled": cancelled, "count": len(cancelled)}

    def due_timers(self, now: datetime | None = None) -> list[dict[str, Any]]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        due: list[dict[str, Any]] = []
        for timer in self.list_timers():
            if parse_iso(timer["fire_at"]) <= current:
                due.append(timer)
        return due

    def mark_timer_fired(self, timer_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE timers SET status = 'fired' WHERE id = ?", (timer_id,))
            self._conn.commit()

    def add_reminder(self, text: str, due_at_iso: str) -> dict[str, Any]:
        due = parse_iso(due_at_iso).replace(microsecond=0).isoformat()
        created = utcnow()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO reminders (text, due_at, status, created_at) VALUES (?, ?, 'open', ?)",
                (text.strip(), due, created),
            )
            self._conn.commit()
            reminder_id = int(cursor.lastrowid)
            row = self._conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return dict(row)

    def list_reminders(self, include_done: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM reminders"
        if not include_done:
            sql += " WHERE status = 'open'"
        sql += " ORDER BY due_at ASC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        return [dict(row) for row in rows]

    def complete_reminder(self, reminder_id: int) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
            if not row:
                return {"ok": False, "error": f"reminder {reminder_id} not found"}
            self._conn.execute("UPDATE reminders SET status = 'done' WHERE id = ?", (int(reminder_id),))
            self._conn.commit()
        return {"ok": True, "reminder": dict(row) | {"status": "done"}}

    def due_reminders(self, now: datetime | None = None) -> list[dict[str, Any]]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        return [item for item in self.list_reminders() if parse_iso(item["due_at"]) <= current]

    def mark_reminder_notified(self, reminder_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE reminders SET status = 'notified' WHERE id = ? AND status = 'open'",
                (reminder_id,),
            )
            self._conn.commit()

    def add_todo(self, text: str, person_name: str | None = None) -> dict[str, Any]:
        created = utcnow()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO todos (text, person_name, status, created_at) VALUES (?, ?, 'open', ?)",
                (text.strip(), person_name, created),
            )
            self._conn.commit()
            todo_id = int(cursor.lastrowid)
            row = self._conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
        return dict(row)

    def list_todos(self, include_done: bool = False, person_name: str | None = None) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if not include_done:
            clauses.append("status = 'open'")
        if person_name:
            clauses.append("lower(ifnull(person_name, '')) = lower(?)")
            params.append(person_name)
        sql = "SELECT * FROM todos"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def complete_todo(self, todo_id: int) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM todos WHERE id = ?", (int(todo_id),)).fetchone()
            if not row:
                return {"ok": False, "error": f"todo {todo_id} not found"}
            self._conn.execute("UPDATE todos SET status = 'done' WHERE id = ?", (int(todo_id),))
            self._conn.commit()
        return {"ok": True, "todo": dict(row) | {"status": "done"}}

    def get_current_time(self) -> dict[str, Any]:
        now = local_now()
        hour = now.strftime("%I").lstrip("0") or "12"
        return {
            "iso": now.replace(microsecond=0).isoformat(),
            "date": f"{now.strftime('%A, %B')} {now.day}, {now.year}",
            "time": f"{hour}:{now.strftime('%M %p')}",
            "timezone": str(now.tzinfo),
        }


class TaskScheduler:
    """Polls the task engine and fires callbacks when timers or reminders expire."""

    def __init__(
        self,
        engine: TaskEngine,
        *,
        interval_seconds: float = 0.25,
        on_timer: Callable[[dict[str, Any]], None] | None = None,
        on_reminder: Callable[[dict[str, Any]], None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ):
        self.engine = engine
        self.interval_seconds = interval_seconds
        self.on_timer = on_timer
        self.on_reminder = on_reminder
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.fired_timers: list[dict[str, Any]] = []
        self.fired_reminders: list[dict[str, Any]] = []

    def tick(self, now: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
        current = now or self.clock()
        timers = self.engine.due_timers(current)
        reminders = self.engine.due_reminders(current)
        for timer in timers:
            self.engine.mark_timer_fired(int(timer["id"]))
            fired = dict(timer) | {"status": "fired"}
            self.fired_timers.append(fired)
            if self.on_timer:
                self.on_timer(fired)
        for reminder in reminders:
            self.engine.mark_reminder_notified(int(reminder["id"]))
            fired = dict(reminder) | {"status": "notified"}
            self.fired_reminders.append(fired)
            if self.on_reminder:
                self.on_reminder(fired)
        return {"timers": timers, "reminders": reminders}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="grok-spot-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self._stop.wait(self.interval_seconds)


def wait_until(predicate: Callable[[], bool], timeout: float = 2.0, interval: float = 0.05) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()
