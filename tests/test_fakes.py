"""The fake client fails the way `ollama.AsyncClient` does (W1)."""

import httpx
import pytest
from ollama import ResponseError

from fakes import FakeAsyncClient, reply, tool_call


async def test_stream_replays_script_and_records_request() -> None:
    client = FakeAsyncClient(streams=[reply("m", content="hello", tool_calls=[tool_call("add", {"x": 1, "y": 2})])])
    stream = await client.chat(model="m", messages=[{"role": "user", "content": "hi"}], tools=[len], stream=True)
    chunks = [c async for c in stream]
    assert "".join(c.message.content or "" for c in chunks) == "hello"
    assert chunks[-1].done
    assert any(c.message.tool_calls for c in chunks)
    (request,) = client.chat_requests()
    assert request.model == "m" and request.messages == [{"role": "user", "content": "hi"}] and request.tools == [len]


async def test_unreachable_stream_raises_connect_error_when_read() -> None:
    client = FakeAsyncClient(unreachable=True)
    stream = await client.chat(model="m", messages=[], stream=True)  # no error yet
    with pytest.raises(httpx.ConnectError):
        async for _ in stream:
            pass


async def test_unreachable_list_ps_and_plain_chat_raise_connection_error() -> None:
    client = FakeAsyncClient(unreachable=True)
    for call in (client.list(), client.ps(), client.chat(model="m", messages=[])):
        with pytest.raises(ConnectionError):
            await call


async def test_told_error_is_raised_once() -> None:
    client = FakeAsyncClient()
    client.errors["list"] = ResponseError("model not found", 404)
    with pytest.raises(ResponseError):
        await client.list()
    assert (await client.list()).models == []
