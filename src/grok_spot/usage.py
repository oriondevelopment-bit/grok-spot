"""Local xAI usage estimate and monthly reset countdown for the round screen.

xAI does not expose a public per-key usage API that grok-spot can poll, so this
tracker is honest about being a local estimate: session minutes recorded on
this device, plus a configurable calendar reset (default: day 1 of each month).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def next_reset(now: datetime, reset_day: int = 1) -> datetime:
    """Return the next monthly reset at 00:00 local, on ``reset_day``."""
    day = max(1, min(28, int(reset_day)))
    this_month = now.replace(day=day, hour=0, minute=0, second=0, microsecond=0)
    if now < this_month:
        return this_month
    year = now.year + (1 if now.month == 12 else 0)
    month = 1 if now.month == 12 else now.month + 1
    return datetime(year, month, day, tzinfo=now.tzinfo)


def previous_reset(now: datetime, reset_day: int = 1) -> datetime:
    nxt = next_reset(now, reset_day)
    year = nxt.year - (1 if nxt.month == 1 else 0)
    month = 12 if nxt.month == 1 else nxt.month - 1
    return datetime(year, month, nxt.day, tzinfo=now.tzinfo)


@dataclass
class UsageSnapshot:
    used_minutes: float
    allowance_minutes: float
    reset_at: datetime
    period_start: datetime
    sessions: int

    @property
    def remaining_minutes(self) -> float:
        return max(0.0, self.allowance_minutes - self.used_minutes)

    @property
    def fraction_used(self) -> float:
        if self.allowance_minutes <= 0:
            return 1.0
        return min(1.0, max(0.0, self.used_minutes / self.allowance_minutes))

    @property
    def seconds_to_reset(self) -> float:
        now = datetime.now(self.reset_at.tzinfo) if self.reset_at.tzinfo else datetime.now()
        return max(0.0, (self.reset_at - now).total_seconds())

    def as_dict(self) -> dict[str, Any]:
        return {
            "used_minutes": round(self.used_minutes, 2),
            "allowance_minutes": self.allowance_minutes,
            "remaining_minutes": round(self.remaining_minutes, 2),
            "fraction_used": round(self.fraction_used, 4),
            "reset_at": self.reset_at.isoformat(),
            "period_start": self.period_start.isoformat(),
            "seconds_to_reset": int(self.seconds_to_reset),
            "sessions": self.sessions,
            "source": "local_estimate",
        }


class UsageTracker:
    def __init__(
        self,
        path: str | Path,
        *,
        allowance_minutes: float = 300.0,
        reset_day: int = 1,
    ):
        self.path = Path(path)
        self.allowance_minutes = float(allowance_minutes)
        self.reset_day = int(reset_day)
        self._used = 0.0
        self._sessions = 0
        self._open_started: float | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        period = str(data.get("period_start") or "")
        now = datetime.now().astimezone()
        start = previous_reset(now, self.reset_day)
        if period:
            try:
                stored = datetime.fromisoformat(period)
                if stored.tzinfo is None:
                    stored = stored.replace(tzinfo=now.tzinfo)
                if stored < start - timedelta(days=1):
                    return
            except ValueError:
                return
        self._used = float(data.get("used_minutes") or 0.0)
        self._sessions = int(data.get("sessions") or 0)

    def _save(self) -> None:
        snap = self.snapshot()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = snap.as_dict()
        payload["saved_at"] = datetime.now().astimezone().isoformat()
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def begin_session(self) -> None:
        self._open_started = time.monotonic()

    def end_session(self) -> float:
        if self._open_started is None:
            return 0.0
        elapsed = max(0.0, time.monotonic() - self._open_started)
        self._open_started = None
        minutes = elapsed / 60.0
        self._used += minutes
        self._sessions += 1
        self._save()
        return minutes

    def add_minutes(self, minutes: float) -> None:
        self._used += max(0.0, float(minutes))
        self._save()

    def snapshot(self, now: datetime | None = None) -> UsageSnapshot:
        current = now or datetime.now().astimezone()
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        live = self._used
        if self._open_started is not None:
            live += max(0.0, (time.monotonic() - self._open_started) / 60.0)
        return UsageSnapshot(
            used_minutes=live,
            allowance_minutes=self.allowance_minutes,
            reset_at=next_reset(current, self.reset_day),
            period_start=previous_reset(current, self.reset_day),
            sessions=self._sessions,
        )
