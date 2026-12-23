"""A status line while the harness waits for a reply's first chunk (waiting-indicator workplan).

Between sending a request and the first token, Ollama sends nothing: a model load
takes about a minute on jebel, and a long prompt minutes more. While that lasts,
`waiting_status` shows, on a terminal only (A3), one line redrawn in place (A1):

    ⠋ waiting for MODEL: loading the model, 0:42

The phase comes from polling `ps` (A2): the model is not listed while it loads,
and a model listed with a context other than the request's `num_ctx` is being
reloaded. The line appears only once the wait has lasted `delay_s` (A5), and is
erased however the wait ends: first chunk, error or Ctrl-C (A4).
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ollama import AsyncClient
from rich.console import Console
from rich.status import Status
from rich.text import Text

from request_settings import RequestSettings

LOADING = "loading the model"
READING = "reading the prompt"

DELAY_S = 1.0
POLL_S = 2.0


def format_elapsed(seconds: float) -> str:
    """`m:ss`, or `h:mm:ss` from an hour on (J1)."""
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _names(model: str) -> set[str]:
    """`foo` and `foo:latest` name the same model."""
    if ":" not in model:
        return {model, f"{model}:latest"}
    if model.endswith(":latest"):
        return {model, model.removesuffix(":latest")}
    return {model}


def phase_from_ps(running, model: str, num_ctx: int | None) -> str:
    """Loading until the model is listed (with the request's context, if it sets one)."""
    names = _names(model)
    for m in running.models:
        if m.model in names or m.name in names:
            if num_ctx is None or m.context_length == num_ctx:
                return READING
    return LOADING


class WaitingText:
    """The status text; rendered on every refresh, so the elapsed time counts by itself."""

    def __init__(self, model: str, started: float) -> None:
        self.model = model
        self.started = started
        self.phase = LOADING

    def __str__(self) -> str:
        return f"waiting for {self.model}: {self.phase}, {format_elapsed(time.monotonic() - self.started)}"

    def __rich__(self) -> Text:
        return Text(str(self))


async def _show_and_poll(
    status: Status, text: WaitingText, client: AsyncClient, num_ctx: int | None, delay_s: float, poll_s: float
) -> None:
    await asyncio.sleep(delay_s)
    while True:
        try:
            text.phase = phase_from_ps(await client.ps(), text.model, num_ctx)
        except Exception:
            pass  # the phase stays; the request itself reports a dead server
        # Drawn only after the first answer, so a loaded model never flashes "loading" (B2).
        status.start()
        await asyncio.sleep(poll_s)


@asynccontextmanager
async def waiting_status(
    console: Console,
    client: AsyncClient,
    model: str,
    settings: RequestSettings,
    *,
    enabled: bool = True,
    delay_s: float | None = None,
    poll_s: float | None = None,
) -> AsyncIterator[None]:
    """Show the status line while the body runs; the body is the first read of a stream.

    `delay_s` and `poll_s` default to `DELAY_S` and `POLL_S`, read at call time.
    """
    if not enabled or not console.is_terminal:
        yield
        return

    text = WaitingText(model, time.monotonic())
    status = Status(text, console=console)
    task = asyncio.create_task(_show_and_poll(
            status,
            text,
            client,
            settings.num_ctx,
            DELAY_S if delay_s is None else delay_s,
            POLL_S if poll_s is None else poll_s,
        ))
    try:
        yield
    finally:
        task.cancel()
        status.stop()  # erases the line; nothing if it never appeared
        await asyncio.wait({task})
        if not task.cancelled():
            task.exception()  # retrieved, so asyncio doesn't warn about it
