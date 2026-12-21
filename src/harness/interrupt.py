"""Ctrl-C handling (W16).

- At a prompt, Python's default SIGINT handler is in place, so `input()` raises
  `KeyboardInterrupt`; the prompt catches it and shows itself again.
- While a command (or a dialog turn) runs, it runs as its own task, and SIGINT
  cancels that task only.

Handlers nest: a dialog turn runs inside the dialog command, so SIGINT goes to the
innermost task, and the outer task's handler comes back when the inner one ends.
"""

import asyncio
import signal
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

T = TypeVar("T")


class _Cancelled:
    def __repr__(self) -> str:
        return "CANCELLED"


CANCELLED: Any = _Cancelled()
"""What `run_interruptible` returns when Ctrl-C cancelled the task."""

_handlers: list[Callable[[], None]] = []


def _install(loop: asyncio.AbstractEventLoop, callback: Callable[[], None]) -> None:
    try:
        loop.add_signal_handler(signal.SIGINT, callback)
    except (NotImplementedError, RuntimeError, ValueError):
        pass  # no signal handling here (not the main thread, or not Unix)


def _restore_default() -> None:
    try:
        asyncio.get_running_loop().remove_signal_handler(signal.SIGINT)
    except (NotImplementedError, RuntimeError, ValueError):
        pass
    try:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    except ValueError:
        pass  # not the main thread


@contextmanager
def sigint_calls(callback: Callable[[], None]) -> Iterator[None]:
    """While inside, SIGINT calls `callback` (on the running loop) instead of raising."""
    loop = asyncio.get_running_loop()
    _handlers.append(callback)
    _install(loop, callback)
    try:
        yield
    finally:
        _handlers.pop()
        if _handlers:
            _install(loop, _handlers[-1])
        else:
            _restore_default()


def read_line(prompt: str) -> str:
    """`input(prompt)` with the default SIGINT handler, so Ctrl-C raises KeyboardInterrupt and Ctrl-D EOFError."""
    _restore_default()
    try:
        return input(prompt)
    finally:
        if _handlers:
            _install(asyncio.get_running_loop(), _handlers[-1])


def uncancel_current_task() -> None:
    """After catching a CancelledError for good, clear the task's cancel request (Python 3.11+)."""
    task = asyncio.current_task()
    if task is not None and hasattr(task, "uncancel"):
        task.uncancel()


async def run_interruptible(awaitable: Awaitable[T]) -> T:
    """Run `awaitable` as its own task that Ctrl-C cancels. Returns `CANCELLED` if it was cancelled."""

    async def guarded() -> T:
        try:
            return await awaitable
        except asyncio.CancelledError:
            uncancel_current_task()
            return CANCELLED

    task = asyncio.ensure_future(guarded())
    with sigint_calls(task.cancel):
        return await task
