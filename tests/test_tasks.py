from datetime import datetime, timedelta, timezone

from grok_spot.tasks import TaskEngine, TaskScheduler


def test_timer_lifecycle(tasks: TaskEngine) -> None:
    timer = tasks.set_timer(30, label="pasta")
    assert timer["status"] == "active"
    listed = tasks.list_timers()
    assert len(listed) == 1
    cancelled = tasks.cancel_timer("pasta")
    assert cancelled["count"] == 1
    assert tasks.list_timers() == []


def test_reminders_and_todos(tasks: TaskEngine) -> None:
    due = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(microsecond=0).isoformat()
    reminder = tasks.add_reminder("call dentist", due)
    assert reminder["status"] == "open"
    assert tasks.list_reminders()[0]["text"] == "call dentist"
    done = tasks.complete_reminder(reminder["id"])
    assert done["ok"] is True
    assert tasks.list_reminders() == []

    todo = tasks.add_todo("buy oat milk", person_name="Jordan")
    assert tasks.list_todos()[0]["text"] == "buy oat milk"
    completed = tasks.complete_todo(todo["id"])
    assert completed["ok"] is True
    assert tasks.list_todos() == []


def test_scheduler_expires_timers_and_reminders(tasks: TaskEngine) -> None:
    fired: list[str] = []
    start = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    tasks.set_timer(5, label="tea", now=start)
    tasks.add_reminder("stretch", (start + timedelta(seconds=4)).isoformat())
    scheduler = TaskScheduler(
        tasks,
        on_timer=lambda item: fired.append(f"timer:{item['label']}"),
        on_reminder=lambda item: fired.append(f"reminder:{item['text']}"),
    )
    early = scheduler.tick(start + timedelta(seconds=2))
    assert early["timers"] == []
    assert early["reminders"] == []
    later = scheduler.tick(start + timedelta(seconds=6))
    assert len(later["timers"]) == 1
    assert len(later["reminders"]) == 1
    assert "timer:tea" in fired
    assert "reminder:stretch" in fired
    assert tasks.list_timers() == []


def test_get_current_time(tasks: TaskEngine) -> None:
    now = tasks.get_current_time()
    assert "iso" in now
    assert "time" in now
    assert "date" in now
