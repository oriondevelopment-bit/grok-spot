from __future__ import annotations

from pathlib import Path

import pytest

from grok_spot.memory import MemoryStore
from grok_spot.tasks import TaskEngine
from grok_spot.tools import ToolRegistry


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "grok-spot.db"


@pytest.fixture
def memory(db_path: Path) -> MemoryStore:
    store = MemoryStore(db_path)
    yield store
    store.close()


@pytest.fixture
def tasks(db_path: Path) -> TaskEngine:
    engine = TaskEngine(db_path)
    yield engine
    engine.close()


@pytest.fixture
def tools(memory: MemoryStore, tasks: TaskEngine) -> ToolRegistry:
    return ToolRegistry(memory, tasks, ha=None, enable_web_search=True, enable_x_search=False)
