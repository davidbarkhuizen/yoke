"""The status line while waiting for the first chunk (waiting-indicator workplan, B1)."""

import asyncio
import sys

import httpx
import pytest
from rich.console import Console

from fakes import FakeAsyncClient, Wait, chunk, done, reply, running_model, tool_call
from harness import waiting
from harness.tether import load_line, prompt, prompt_and_handle_tool_calls
from harness.waiting import LOADING, READING, format_elapsed, phase_from_ps, waiting_status
from model.model import PromptStats, RawPromptRequest, Tool
from request_settings import RequestSettings

M = "m"
SHOW_CURSOR = "\x1b[?25h"
HIDE_CURSOR = "\x1b[?25l"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """A short delay and fast polling, so a 0.5 s gap shows the status and several polls."""
    monkeypatch.setattr(waiting, "DELAY_S", 0.05)
    monkeypatch.setattr(waiting, "POLL_S", 0.05)


def terminal() -> Console:
    """A terminal console writing to the same stdout the stream is printed to."""
    return Console(file=sys.stdout, force_terminal=True, width=120)


def request(num_ctx: int | None = None, tools=()) -> RawPromptRequest:
    return RawPromptRequest(
        system_prompt="", user_prompts=["hi"], tools=list(tools), settings=RequestSettings(num_ctx=num_ctx)
    )


def gap(seconds: float = 0.5) -> list:
    return [Wait(seconds), *reply(M, content="hello")]


def ps_calls(client: FakeAsyncClient) -> int:
    return sum(1 for r in client.requests if r.method == "ps")


# -- the phases ----------------------------------------------------------------


async def test_loading_then_reading(capsys) -> None:
    client = FakeAsyncClient(streams=[gap()], ps_answers=[[], [], [running_model(M, 32768)]])
    await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert f"waiting for {M}: {LOADING}, 0:00" in out
    assert f"waiting for {M}: {READING}, 0:00" in out
    assert out.index(LOADING) < out.index(READING)


async def test_a_loaded_model_never_shows_loading(capsys) -> None:
    client = FakeAsyncClient(streams=[gap()], ps_answers=[[running_model(M, 32768)]])
    await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert READING in out and LOADING not in out


@pytest.mark.parametrize(
    "listed, num_ctx, phase",
    [
        ([], None, LOADING),
        ([running_model(M, 32768)], None, READING),
        ([running_model(M, 32768)], 8192, LOADING),
        ([running_model(M, 8192)], 8192, READING),
        ([running_model("other", 8192)], 8192, LOADING),
        ([running_model(f"{M}:latest", 8192)], None, READING),
    ],
)
def test_phase_from_ps(listed, num_ctx, phase) -> None:
    from ollama import ProcessResponse

    assert phase_from_ps(ProcessResponse(models=listed), M, num_ctx) == phase


async def test_a_reload_reads_loading_until_the_context_matches(capsys) -> None:
    client = FakeAsyncClient(
        streams=[gap()], ps_answers=[[running_model(M, 32768)], [running_model(M, 32768)], [running_model(M, 8192)]]
    )
    await prompt(terminal(), client, M, request(num_ctx=8192))
    out = capsys.readouterr().out
    assert out.index(LOADING) < out.index(READING)


# -- when it shows nothing -------------------------------------------------------


async def test_a_quick_reply_shows_nothing_and_never_polls(capsys) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="hello")])
    await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert "waiting for" not in out and HIDE_CURSOR not in out
    assert ps_calls(client) == 0


async def test_not_a_terminal_shows_nothing_and_never_polls(console) -> None:
    client = FakeAsyncClient(streams=[gap()])
    await prompt(console, client, M, request())
    assert "waiting for" not in console.text()
    assert ps_calls(client) == 0


async def test_switched_off_shows_nothing_and_never_polls(capsys) -> None:
    client = FakeAsyncClient(streams=[gap()])
    await prompt(terminal(), client, M, request(), show_waiting=False)
    assert "waiting for" not in capsys.readouterr().out
    assert ps_calls(client) == 0


# -- stopping cleanly --------------------------------------------------------------


def tasks_left() -> set:
    return {t for t in asyncio.all_tasks() if t is not asyncio.current_task()}


async def test_the_status_is_erased_before_the_first_chunk_is_printed(capsys) -> None:
    client = FakeAsyncClient(streams=[gap(0.3)])
    await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert HIDE_CURSOR in out
    assert out.rindex(SHOW_CURSOR) < out.index("hello")
    assert tasks_left() == set()


async def test_a_failure_during_the_gap_stops_the_status(capsys) -> None:
    client = FakeAsyncClient(streams=[[Wait(0.3), httpx.ReadError("connection reset by peer")]])
    with pytest.raises(httpx.ReadError):
        await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert "waiting for" in out
    assert SHOW_CURSOR in out[out.rindex("waiting for") :]
    assert tasks_left() == set()


async def test_cancelling_during_the_gap_stops_the_status(capsys) -> None:
    client = FakeAsyncClient(streams=[gap(5.0)])
    task = asyncio.create_task(prompt(terminal(), client, M, request()))
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    out = capsys.readouterr().out
    assert "waiting for" in out
    assert SHOW_CURSOR in out[out.rindex("waiting for") :]
    assert tasks_left() == set()


async def test_ps_failing_keeps_the_status_and_the_clock(capsys) -> None:
    client = FakeAsyncClient(streams=[[Wait(1.2), *reply(M, content="hello")]])

    async def broken_ps():
        raise ConnectionError("Failed to connect to Ollama (fake)")

    client.ps = broken_ps  # type: ignore[method-assign]
    rsp = await prompt(terminal(), client, M, request())
    out = capsys.readouterr().out
    assert not rsp.failed and rsp.content == "hello"
    assert f"{LOADING}, 0:01" in out


async def test_the_context_manager_on_its_own(capsys) -> None:
    client = FakeAsyncClient(ps_answers=[[running_model(M, 32768)]])
    async with waiting_status(terminal(), client, M, RequestSettings(), delay_s=0.01, poll_s=0.01):
        await asyncio.sleep(0.2)
    out = capsys.readouterr().out
    assert READING in out
    assert tasks_left() == set()


# -- tool rounds ---------------------------------------------------------------------


async def echo(text: str) -> str:
    """echoes text

    Args:
        text: what to echo
    """
    return text


async def test_every_tool_round_gets_its_own_status(capsys) -> None:
    client = FakeAsyncClient(
        streams=[
            [Wait(0.3), *reply(M, tool_calls=[tool_call("echo", {"text": "x"})])],
            [Wait(0.3), *reply(M, content="done")],
        ]
    )
    rsp = await prompt_and_handle_tool_calls(terminal(), client, M, request(tools=[Tool(echo, [])]), max_tool_rounds=3)
    assert rsp.content == "done"
    out = capsys.readouterr().out
    assert out.count(HIDE_CURSOR) == 2


# -- the load line and the elapsed time ------------------------------------------------


def stats(load_s: float) -> PromptStats:
    return PromptStats(
        model=M,
        done_reason="stop",
        total_duration_s=load_s + 1,
        load_duration_s=load_s,
        prompt_eval_count=1,
        prompt_eval_duration_s=1,
        eval_count=1,
        eval_duration_s=1,
    )


def test_load_line() -> None:
    assert load_line(stats(57.4)) == "model loaded in 57.4 seconds"
    assert load_line(stats(1.0)) == "model loaded in 1.0 seconds"
    assert load_line(stats(0.2)) is None


async def test_the_load_line_is_printed_after_the_stats(capsys, console) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, content="hi"), done(M, load_duration=57_400_000_000)]])
    await prompt(console, client, M, request())
    lines = capsys.readouterr().out.splitlines()
    assert "tokens generated in" in lines[-2]
    assert lines[-1] == "model loaded in 57.4 seconds"


async def test_a_short_load_prints_no_load_line(capsys, console) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, content="hi"), done(M, load_duration=200_000_000)]])
    await prompt(console, client, M, request())
    assert "model loaded" not in capsys.readouterr().out


@pytest.mark.parametrize("seconds, text", [(0, "0:00"), (42.9, "0:42"), (190, "3:10"), (3725, "1:02:05")])
def test_format_elapsed(seconds, text) -> None:
    assert format_elapsed(seconds) == text
