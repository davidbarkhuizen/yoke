import pytest

from config import YokeConfig
from fakes import FakeAsyncClient
from harness.command.commands import call_tool as call_tool_module
from harness.command.commands.call_tool import CallToolCommand
from model.model import Tool

received: list = []


async def flagged(flag: bool) -> str:
    """takes a flag

    Args:
        flag: the flag
    """
    received.append(flag)
    return "ok"


@pytest.fixture
def command(console) -> CallToolCommand:
    return CallToolCommand(YokeConfig(), FakeAsyncClient(), console)  # type: ignore[arg-type]


async def test_tool_without_arguments_succeeds(command) -> None:
    assert await command.execute("m", "get_current_date_time") is True


async def test_failing_tool_returns_false_and_shows_the_error_once(command, console, capsys) -> None:
    assert await command.execute("m", 'divide {"dividend": 1, "divisor": 0}') is False
    shown = console.text() + capsys.readouterr().out
    assert shown.count("error: divide failed: ZeroDivisionError") == 1


async def test_result_is_shown_once(command, console, capsys) -> None:
    assert await command.execute("m", 'divide {"dividend": 1, "divisor": 4}') is True
    shown = console.text() + capsys.readouterr().out
    assert shown.count("0.25") == 1


async def test_invalid_json_prints_usage(command, console) -> None:
    assert await command.execute("m", "x {not json}") is False
    assert "usage: call-tool" in console.text()


async def test_non_object_json_prints_usage(command, console) -> None:
    assert await command.execute("m", "divide [1, 2]") is False
    assert "usage: call-tool" in console.text()


async def test_no_tool_name_prints_usage(command, console) -> None:
    assert await command.execute("m", "") is False
    assert "usage: call-tool" in console.text()


async def test_json_true_reaches_the_tool_as_true(command, monkeypatch) -> None:
    received.clear()
    monkeypatch.setattr(call_tool_module, "load_tools", lambda: [Tool(flagged, [])])
    assert await command.execute("m", 'flagged {"flag": true}') is True
    assert received == [True]
