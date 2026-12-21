"""The harness loop: input reaches commands as typed, and Ctrl-C / Ctrl-D behave (W15, W16)."""

import builtins
import os
import signal
from collections.abc import Callable

import pytest

from config import YokeConfig
from fakes import FakeAsyncClient, Wait, chunk, listed_model, reply
from harness import yoke as yoke_module
from harness.command.commands import call_tool as call_tool_module
from harness.yoke import harness_llm, parse_command_line
from model.model import Tool

M = YokeConfig().ollama.default_model


def scripted_input(monkeypatch: pytest.MonkeyPatch, *items: str | BaseException | Callable[[], str]) -> None:
    """Patch input(): each item is a line, an exception to raise, or a function giving the line."""
    queue = list(items)

    def fake_input(prompt: str = "") -> str:
        if not queue:
            raise EOFError
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item() if callable(item) else item

    monkeypatch.setattr(builtins, "input", fake_input)


@pytest.fixture
def run(console, workdir, monkeypatch):
    monkeypatch.setattr(yoke_module, "new_markdown_console", lambda: console)

    async def run(client: FakeAsyncClient) -> None:
        await harness_llm(client, YokeConfig())  # type: ignore[arg-type]

    return run


def test_parse_command_line_keeps_the_rest_as_typed() -> None:
    assert parse_command_line("  USE-MODEL   Foo:Bar  ") == ("use-model", "Foo:Bar")
    assert parse_command_line("? What  Is X") == ("?", "What  Is X")
    assert parse_command_line("help") == ("help", "")
    assert parse_command_line("   ") is None


async def test_query_text_reaches_the_model_unchanged(run, monkeypatch) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="ok")])
    scripted_input(monkeypatch, "? What  Is X", "exit")
    await run(client)
    (request,) = client.chat_requests()
    assert request.messages[-1] == {"role": "user", "content": "What  Is X"}


async def test_command_name_is_matched_case_blind_and_its_argument_kept(run, monkeypatch) -> None:
    client = FakeAsyncClient(models=[listed_model("Foo")], streams=[reply("Foo", content="ok")])
    scripted_input(monkeypatch, "USE-MODEL Foo", "? hi", "QUIT")
    await run(client)
    assert client.chat_requests()[0].model == "Foo"


async def test_call_tool_json_keeps_inner_whitespace(run, monkeypatch) -> None:
    received: list[str] = []

    async def keep(s: str) -> str:
        """keeps s

        Args:
            s: the text
        """
        received.append(s)
        return s

    monkeypatch.setattr(call_tool_module, "load_tools", lambda: [Tool(keep, [])])
    scripted_input(monkeypatch, 'call-tool keep {"s": "a  b"}', "exit")
    await run(FakeAsyncClient())
    assert received == ["a  b"]


async def test_ctrl_d_ends_the_loop(run, monkeypatch, console) -> None:
    scripted_input(monkeypatch, EOFError())
    await run(FakeAsyncClient())  # returns instead of raising


async def test_ctrl_c_at_the_prompt_gives_a_fresh_prompt(run, monkeypatch, console) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="answer")])
    scripted_input(monkeypatch, KeyboardInterrupt(), "? next", "exit")
    await run(client)
    assert len(client.chat_requests()) == 1


async def test_ctrl_c_during_a_request_cancels_only_that_command(run, monkeypatch, console) -> None:
    client = FakeAsyncClient(
        streams=[[chunk(M, content="partial"), Wait(30)], reply(M, content="second answer")]
    )

    def interrupt_soon() -> str:
        import asyncio

        asyncio.get_running_loop().call_later(0.2, os.kill, os.getpid(), signal.SIGINT)
        return "? slow"

    scripted_input(monkeypatch, interrupt_soon, "? fast", "exit")
    await run(client)
    assert "cancelled" in console.text()
    assert len(client.chat_requests()) == 2
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


async def test_ctrl_d_in_dialog_returns_to_the_harness_prompt(run, monkeypatch, console) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="after dialog")])
    scripted_input(monkeypatch, "dialog", EOFError(), "? still here", "exit")
    await run(client)
    assert client.chat_requests()[0].messages[-1]["content"] == "still here"


async def test_ctrl_c_at_the_dialog_prompt_clears_the_line(run, monkeypatch, console) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="a")])
    scripted_input(monkeypatch, "dialog", KeyboardInterrupt(), "hello", "!exit", "exit")
    await run(client)
    assert client.chat_requests()[0].messages[-1]["content"] == "hello"


async def test_unknown_command_is_reported(run, monkeypatch, console) -> None:
    scripted_input(monkeypatch, "frobnicate now", "exit")
    await run(FakeAsyncClient())
    assert "error: unknown command frobnicate" in console.text()
