import builtins

from config import HarnessConfig, YokeConfig
from fakes import FakeAsyncClient, reply, tool_call
from harness.command.commands.dialog import DialogCommand
from harness.tether import prompt, prompt_and_handle_tool_calls
from helpers import unanswered_tool_calls
from markdown.display import RESPONSE_RULE, rule
from model.model import RawPromptRequest, Tool

M = "m"


async def echo(text: str) -> str:
    """echoes text

    Args:
        text: what to echo
    """
    return text


async def boom() -> str:
    """always fails"""
    raise RuntimeError("bang")


TOOLS = [Tool(echo, []), Tool(boom, [])]


def request(text: str = "hi", tools=TOOLS) -> RawPromptRequest:
    return RawPromptRequest(system_prompt="", user_prompts=[text], tools=tools)


def always_calls_tools(rounds: int) -> list:
    return [reply(M, tool_calls=[tool_call("echo", {"text": f"r{i}"})]) for i in range(rounds)]


async def test_loop_stops_at_the_cap_with_consistent_history(console) -> None:
    client = FakeAsyncClient(streams=[*always_calls_tools(4), reply(M, content="best effort")])
    rsp = await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=3)

    chats = client.chat_requests()
    assert len(chats) == 1 + 3 + 1  # first request, three tool rounds, one last request without tools
    assert all(len(c.tools) == len(TOOLS) for c in chats[:-1])
    assert chats[-1].tools == []
    assert rsp.failed and rsp.failure_error == "tool round limit (3) reached"
    assert rsp.content == "best effort"
    assert unanswered_tool_calls(rsp.message_history) == []
    assert unanswered_tool_calls(chats[-1].messages) == []
    assert "error: tool round limit (3) reached" in console.text()


async def test_tool_calls_in_the_last_request_are_answered_too(console) -> None:
    client = FakeAsyncClient(streams=always_calls_tools(5))
    rsp = await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=1)
    assert rsp.tool_calls == []
    assert unanswered_tool_calls(rsp.message_history) == []


async def test_model_receives_tool_errors_as_text(console) -> None:
    client = FakeAsyncClient(
        streams=[reply(M, tool_calls=[tool_call("missing"), tool_call("boom")]), reply(M, content="sorry")]
    )
    rsp = await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=10)
    assert not rsp.failed
    tool_messages = [m for m in client.chat_requests()[1].messages if m["role"] == "tool"]
    assert [m["content"] for m in tool_messages] == [
        "error: no tool named missing; available: boom, echo",
        "error: boom failed: RuntimeError: bang",
    ]


async def test_follow_up_requests_get_the_same_tools(console) -> None:
    client = FakeAsyncClient(streams=[*always_calls_tools(2), reply(M, content="done")])
    rsp = await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=10)
    assert not rsp.failed and rsp.content == "done"
    chats = client.chat_requests()
    assert len(chats) == 3
    assert all(c.tools == [t.function for t in TOOLS] for c in chats)


async def test_system_prompt_only_when_given(console) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="a"), reply(M, content="b")])
    await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=1)
    rq = RawPromptRequest(system_prompt="be brief", user_prompts=["x"], tools=[])
    await prompt_and_handle_tool_calls(console, client, M, rq, max_tool_rounds=1)
    first, second = client.chat_requests()
    assert [m["role"] for m in first.messages] == ["user"]
    assert [m["role"] for m in second.messages] == ["system", "user"]


async def test_capped_dialog_turn_leaves_a_valid_history_for_the_next_turn(console, workdir, monkeypatch) -> None:
    config = YokeConfig(harness=HarnessConfig(max_tool_rounds=2))
    client = FakeAsyncClient(
        streams=[
            *[reply(M, tool_calls=[tool_call("get_current_date_time")]) for _ in range(3)],
            reply(M, content="capped answer"),
            reply(M, content="second answer"),
        ]
    )
    lines = iter(["first", "second", "!exit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(lines))

    assert await DialogCommand(config, client, console).execute(M, "") is True  # type: ignore[arg-type]

    chats = client.chat_requests()
    second_turn = chats[-1]
    assert second_turn.messages[-1] == {"role": "user", "content": "second"}
    assert unanswered_tool_calls(second_turn.messages) == []
    assert any(m.get("tool_calls") for m in second_turn.messages)


async def test_no_closing_rule_without_content(console, capsys) -> None:
    """Finding 6: the closing separator is printed only after streamed content."""
    client = FakeAsyncClient(streams=[reply(M, tool_calls=[tool_call("echo", {"text": "x"})]), reply(M, content="hi")])
    rq = RawPromptRequest(system_prompt="", user_prompts=["q"], tools=TOOLS)

    await prompt(console, client, M, rq)
    assert rule(RESPONSE_RULE) not in capsys.readouterr().out
    await prompt(console, client, M, rq)
    assert capsys.readouterr().out.count(rule(RESPONSE_RULE)) == 2


# -- U2: the thinking rule and line ends (small-fixes workplan, N4) ---------------------

import asyncio  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402

from fakes import Wait, chunk, done  # noqa: E402
from markdown.display import THINKING_RULE  # noqa: E402

THINK = rule(THINKING_RULE)
RESP = rule(RESPONSE_RULE)


async def test_thinking_then_an_answer(console, capsys) -> None:
    client = FakeAsyncClient(streams=[reply(M, thinking="pondering", content="answer")])
    await prompt(console, client, M, request(tools=[]))
    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == [THINK, "pondering", RESP, "answer", RESP]
    assert lines[5].startswith("10 prompt tokens") and lines[6].startswith("20 tokens generated")


async def test_an_answer_without_thinking_has_no_thinking_rule_and_no_blank_line(console, capsys) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="answer")])
    await prompt(console, client, M, request(tools=[]))
    out = capsys.readouterr().out
    assert THINK not in out
    assert out.splitlines()[:3] == [RESP, "answer", RESP]


async def test_thinking_then_tool_calls_ends_the_line_before_the_stats(console, capsys) -> None:
    client = FakeAsyncClient(streams=[reply(M, thinking="let me call echo", tool_calls=[tool_call("echo", {"text": "x"})])])
    await prompt(console, client, M, request())
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == [THINK, "let me call echo"]
    assert lines[2].startswith("10 prompt tokens")


async def test_thinking_cut_off_by_length_ends_the_line(console, capsys) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, thinking="still thinking"), done(M, done_reason="length")]])
    await prompt(console, client, M, request(tools=[]))
    lines = capsys.readouterr().out.splitlines()
    assert lines[:3][1] == "still thinking"
    assert lines[2].startswith("10 prompt tokens")


async def test_thinking_ending_in_a_newline_gets_no_blank_line(console, capsys) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, thinking="done thinking\n"), done(M)]])
    await prompt(console, client, M, request(tools=[]))
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "done thinking" and lines[2].startswith("10 prompt tokens")


async def test_a_stream_failing_mid_thinking_leaves_the_line_ended(console, capsys) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, thinking="half a thou"), httpx.ReadTimeout("slow")]])
    with pytest.raises(httpx.ReadTimeout):
        await prompt(console, client, M, request(tools=[]))
    out = capsys.readouterr().out
    assert out.endswith("half a thou\n")


async def test_a_stream_cancelled_mid_thinking_leaves_the_line_ended(console, capsys) -> None:
    client = FakeAsyncClient(streams=[[chunk(M, thinking="half a thou"), Wait(10)]])
    task = asyncio.create_task(prompt(console, client, M, request(tools=[])))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert capsys.readouterr().out.endswith("half a thou\n")


async def test_each_tool_round_gets_its_own_thinking_rule(console, capsys) -> None:
    client = FakeAsyncClient(
        streams=[
            reply(M, thinking="first", tool_calls=[tool_call("echo", {"text": "x"})]),
            reply(M, thinking="second", content="ok"),
        ]
    )
    await prompt_and_handle_tool_calls(console, client, M, request(), max_tool_rounds=3)
    out = capsys.readouterr().out
    assert out.count(THINK) == 2
    assert all(line.startswith(("10 prompt", "20 tokens")) for line in out.splitlines() if "per second" in line)
