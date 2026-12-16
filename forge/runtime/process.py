"""Shared lifecycle helpers for long-running Forge processes."""

import asyncio
import signal
from collections.abc import Awaitable, Callable


def install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signal_number, stop.set)


async def wait_or_sleep(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def run_until_stopped(
    stop: asyncio.Event,
    operation: Callable[[], Awaitable[bool]],
    idle_seconds: float,
) -> None:
    while not stop.is_set():
        if not await operation():
            await wait_or_sleep(stop, idle_seconds)
