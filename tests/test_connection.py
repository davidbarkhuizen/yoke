"""Connection and server errors are reported once, by execute_harness_command (finding 17, E1)."""

import httpx
from ollama import ResponseError

from config import YokeConfig
from fakes import FakeAsyncClient, chunk
from harness import raw_log
from harness.command.command_logic import execute_harness_command
from harness.command.commands.list_models import ListModelsCommand
from harness.command.commands.ps import PSCommand
from harness.command.commands.query import QueryCommand

M = "m"


async def run(console, command_type, client, args: str = "") -> bool:
    return await execute_harness_command(console, M, command_type(YokeConfig(), client, console), args)


async def test_streamed_chat_that_cannot_connect(workdir, console) -> None:
    raw_log.configure(workdir / "logs")
    assert await run(console, QueryCommand, FakeAsyncClient(unreachable=True), "hi") is False
    out = console.text()
    assert out.count("error: cannot reach ollama at localhost:11434") == 1
    assert "Traceback" not in out
    (log_file,) = (workdir / "logs").glob("*.log")
    assert "failed: ConnectError" in log_file.read_text()


async def test_list_that_cannot_connect(console) -> None:
    assert await run(console, ListModelsCommand, FakeAsyncClient(unreachable=True)) is False
    assert "error: cannot reach ollama at localhost:11434" in console.text()


async def test_lost_connection_mid_stream(workdir, console) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, content="half"), httpx.ReadError("connection reset by peer")]])
    assert await run(console, QueryCommand, client, "hi") is False
    out = console.text()
    assert "error: lost connection to ollama at localhost:11434: ReadError: connection reset by peer" in out
    assert "Traceback" not in out


async def test_server_error(workdir, console) -> None:
    client = FakeAsyncClient()
    client.errors["chat"] = ResponseError("model not found", 404)
    assert await run(console, QueryCommand, client, "hi") is False
    assert "error: ollama: model not found (status 404)" in console.text()


async def test_ps_uses_the_public_method(console) -> None:
    client = FakeAsyncClient()
    assert await run(console, PSCommand, client) is True
    assert [r.method for r in client.requests] == ["ps"]
