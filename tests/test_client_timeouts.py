"""Timeouts and TCP keepalive on the Ollama client (client-timeout workplan, V1).

The local servers are asyncio servers on 127.0.0.1 that answer as slowly as a test needs.
"""

import asyncio
import errno
import json
import socket
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from config import OllamaConfig, YokeConfig
from entrypoint import main
from fakes import FakeAsyncClient, chunk
from harness import raw_log
from harness.client import client_transport, keepalive_options, new_async_ollama_client
from harness.command.command_logic import caused_by_errno, execute_harness_command
from harness.command.commands.list_models import ListModelsCommand
from harness.command.commands.query import QueryCommand

M = "m"
LINUX = sys.platform.startswith("linux")


def ndjson_chunk(obj: dict) -> bytes:
    line = json.dumps(obj).encode() + b"\n"
    return b"%x\r\n%s\r\n" % (len(line), line)


HEADERS = b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\nTransfer-Encoding: chunked\r\n\r\n"
FIRST = ndjson_chunk({"model": M, "message": {"role": "assistant", "content": "half"}, "done": False})
LAST = ndjson_chunk(
    {"model": M, "message": {"role": "assistant", "content": " done"}, "done": True, "done_reason": "stop",
     "prompt_eval_count": 1, "prompt_eval_duration": 1, "eval_count": 1, "eval_duration": 1}
) + b"0\r\n\r\n"


@asynccontextmanager
async def local_server(behaviour: str, delay: float = 0.0):
    """
    - silent: accepts, reads the request, never answers
    - stall: sends headers and one chunk, then nothing
    - slow: waits `delay` seconds, then streams a whole reply
    """

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.readuntil(b"\r\n\r\n")
            if behaviour == "stall":
                writer.write(HEADERS + FIRST)
                await writer.drain()
            elif behaviour == "slow":
                await asyncio.sleep(delay)
                writer.write(HEADERS + FIRST + LAST)
                await writer.drain()
            await asyncio.sleep(30)
        except (asyncio.CancelledError, ConnectionError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    try:
        yield server.sockets[0].getsockname()[1]
    finally:
        server.close()


def config_for(port: int, **ollama) -> YokeConfig:
    return YokeConfig(ollama=replace(OllamaConfig(), host="127.0.0.1", port=port, **ollama))


async def run(console, config: YokeConfig, command_type, args: str = "") -> bool:
    client = new_async_ollama_client(config.ollama)
    try:
        return await execute_harness_command(console, M, command_type(config, client, console), args)
    finally:
        await client.close()


def error_lines(console) -> list[str]:
    return [line for line in console.text().splitlines() if line.startswith("error: ")]


# -- config -----------------------------------------------------------------------------


def test_defaults() -> None:
    o = OllamaConfig()
    assert (o.connect_timeout_s, o.read_timeout_s, o.dead_server_after_s) == (10, 3600, 60)


def write_config(workdir: Path, **ollama) -> None:
    (workdir / "c.json").write_text(json.dumps({"ollama": ollama}))


def test_null_turns_off_the_read_timeout_and_keepalive(workdir, monkeypatch) -> None:
    import entrypoint

    seen = {}

    async def fake_yoke(config) -> None:
        seen["ollama"] = config.ollama

    monkeypatch.setattr(entrypoint, "yoke", fake_yoke)
    write_config(workdir, read_timeout_s=None, dead_server_after_s=None, connect_timeout_s=2.5)
    assert main(["--config", "c.json"]) == 0
    assert (seen["ollama"].read_timeout_s, seen["ollama"].dead_server_after_s) == (None, None)
    assert seen["ollama"].connect_timeout_s == 2.5


@pytest.mark.parametrize(
    "field, value", [("connect_timeout_s", 0), ("read_timeout_s", -1), ("dead_server_after_s", True),
                     ("connect_timeout_s", None), ("read_timeout_s", "long")]
)
def test_bad_values_exit_2_with_one_line(workdir, capsys, field, value) -> None:
    write_config(workdir, **{field: value})
    assert main(["--config", "c.json"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("c.json is invalid") and err.count("\n") == 1


# -- options --------------------------------------------------------------------------------


def test_linux_options() -> None:
    linux = SimpleNamespace(SOL_SOCKET=1, SO_KEEPALIVE=9, IPPROTO_TCP=6, TCP_KEEPIDLE=4, TCP_KEEPINTVL=5,
                            TCP_KEEPCNT=6, TCP_USER_TIMEOUT=18)
    assert keepalive_options(60, linux) == [(1, 9, 1), (6, 4, 30), (6, 5, 10), (6, 6, 3), (6, 18, 60000)]


def test_macos_uses_tcp_keepalive_for_the_idle_time() -> None:
    macos = SimpleNamespace(SOL_SOCKET=0xFFFF, SO_KEEPALIVE=8, IPPROTO_TCP=6, TCP_KEEPALIVE=0x10,
                            TCP_KEEPINTVL=0x101, TCP_KEEPCNT=0x102)
    assert keepalive_options(60, macos) == [(0xFFFF, 8, 1), (6, 0x10, 30), (6, 0x101, 10), (6, 0x102, 3)]


def test_only_so_keepalive_where_that_is_all() -> None:
    bare = SimpleNamespace(SOL_SOCKET=0xFFFF, SO_KEEPALIVE=8, IPPROTO_TCP=6)
    assert keepalive_options(60, bare) == [(0xFFFF, 8, 1)]


def test_none_turns_keepalive_off() -> None:
    assert keepalive_options(None) == []


@pytest.mark.skipif(not LINUX, reason="TCP_KEEPIDLE and TCP_USER_TIMEOUT are Linux options")
async def test_the_options_reach_the_live_socket() -> None:
    async with local_server("slow") as port:
        async with httpx.AsyncClient(transport=client_transport(OllamaConfig())) as client:
            async with client.stream("POST", f"http://127.0.0.1:{port}/api/chat", content=b"{}") as response:
                sock = response.extensions["network_stream"].get_extra_info("socket")
                assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) == 1
                assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE) == 30
                assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL) == 10
                assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT) == 3
                assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT) == 60000


# -- read backstop (C4) and messages (C6) ---------------------------------------------------------


async def test_a_silent_server_gives_one_no_response_line_for_a_query(workdir, console) -> None:
    async with local_server("silent") as port:
        assert await run(console, config_for(port, read_timeout_s=0.2), QueryCommand, "hi") is False
    assert error_lines(console) == [
        f"error: no response from ollama at 127.0.0.1:{port} for 0.2 s; for longer prompts, raise ollama.read_timeout_s"
    ]


async def test_a_silent_server_gives_one_no_response_line_for_list_models(console) -> None:
    async with local_server("silent") as port:
        assert await run(console, config_for(port, read_timeout_s=0.2), ListModelsCommand) is False
    assert len(error_lines(console)) == 1 and "no response from ollama" in error_lines(console)[0]


async def test_a_stalled_stream_shows_its_text_then_the_error_on_its_own_line(workdir, console, capsys) -> None:
    raw_log.configure(workdir / "logs")
    async with local_server("stall") as port:
        assert await run(console, config_for(port, read_timeout_s=0.3), QueryCommand, "hi") is False
    assert capsys.readouterr().out.endswith("half\n")
    assert len(error_lines(console)) == 1 and "no response from ollama" in error_lines(console)[0]
    (log_file,) = (workdir / "logs").glob("*.log")
    assert "failed: ReadTimeout" in log_file.read_text()


async def test_a_connect_timeout_says_cannot_reach(workdir, console) -> None:
    client = FakeAsyncClient()
    client.errors["chat"] = httpx.ConnectTimeout("timed out")
    assert await execute_harness_command(console, M, QueryCommand(YokeConfig(), client, console), "hi") is False
    assert error_lines(console) == ["error: cannot reach ollama at localhost:11434"]


def read_error_from_errno(number: int) -> httpx.ReadError:
    try:
        try:
            raise OSError(number, "Connection timed out")
        except OSError as os_error:
            raise httpx.ReadError(str(os_error)) from os_error
    except httpx.ReadError as e:
        return e


async def test_keepalive_giving_up_says_no_answer(workdir, console) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, content="half"), read_error_from_errno(errno.ETIMEDOUT)]])
    assert await execute_harness_command(console, M, QueryCommand(YokeConfig(), client, console), "hi") is False
    assert error_lines(console) == ["error: lost connection to ollama at localhost:11434: no answer for 60 s"]


async def test_other_read_errors_keep_the_generic_line(workdir, console) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, content="half"), read_error_from_errno(errno.ECONNRESET)]])
    assert await execute_harness_command(console, M, QueryCommand(YokeConfig(), client, console), "hi") is False
    (line,) = error_lines(console)
    assert line.startswith("error: lost connection to ollama at localhost:11434: ReadError:")


def test_caused_by_errno_walks_the_chain_and_stops_on_cycles() -> None:
    assert caused_by_errno(read_error_from_errno(errno.ETIMEDOUT), errno.ETIMEDOUT)
    assert not caused_by_errno(read_error_from_errno(errno.ECONNRESET), errno.ETIMEDOUT)
    a, b = ValueError("a"), ValueError("b")
    a.__cause__, b.__cause__ = b, a
    assert not caused_by_errno(a, errno.ETIMEDOUT)


# -- normal use ---------------------------------------------------------------------------------------


async def test_a_slow_first_token_within_the_timeouts_succeeds(workdir, console, capsys) -> None:
    # A silent wait longer than the keepalive idle time is no error while the peer answers probes.
    async with local_server("slow", delay=1.2) as port:
        config = config_for(port, read_timeout_s=5, dead_server_after_s=2)
        assert await run(console, config, QueryCommand, "hi") is True
    assert error_lines(console) == []
    assert "half done" in capsys.readouterr().out
