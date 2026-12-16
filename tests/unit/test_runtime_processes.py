import asyncio
import sys
import types

import pytest

from forge.core.task.context import TaskContext
from forge.runtime.handlers import load_handlers
from forge.runtime.process import run_until_stopped


async def example_handler(context: TaskContext) -> int:
    return 1


def test_load_handlers_uses_explicit_trusted_module_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = types.ModuleType("test_application_handlers")
    module.HANDLERS = {"example": example_handler}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)

    registry = load_handlers(f" , {module.__name__}, ")

    assert registry.resolve("example") is example_handler


def test_load_handlers_rejects_non_async_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("invalid_application_handlers")
    module.HANDLERS = {"invalid": lambda context: None}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)

    with pytest.raises(TypeError, match="must be an async callable"):
        load_handlers(module.__name__)


async def test_process_loop_stops_without_another_poll() -> None:
    stop = asyncio.Event()
    calls = 0

    async def poll() -> bool:
        nonlocal calls
        calls += 1
        stop.set()
        return False

    await run_until_stopped(stop, poll, idle_seconds=60)

    assert calls == 1
