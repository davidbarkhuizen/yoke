import types

import pytest

from fakes import tool_call
from harness.tool import tool_registry
from harness.tool.tool_logic import call_tool
from harness.tool.tool_registry import load_tools
from model.model import Tool, ToolTag

calls: list[dict] = []


async def record(a: int, b: int = 0) -> str:
    """records its arguments

    Args:
        a: first
        b: second
    """
    calls.append({"a": a, "b": b})
    return str(a + b)


@pytest.fixture(autouse=True)
def clear_calls():
    calls.clear()


async def test_unknown_tool_gives_error_result(console) -> None:
    tools = [Tool(record, [])]
    result = await call_tool(console, tools, tool_call("nope", {}))
    assert result.is_error
    assert result.text == "error: no tool named nope; available: record"
    assert "error: no tool named nope" in console.text()


async def test_divide_by_zero_gives_error_result_naming_the_exception(console) -> None:
    result = await call_tool(console, load_tools(), tool_call("divide", {"dividend": 1, "divisor": 0}))
    assert result.is_error
    assert result.text.startswith("error: divide failed: ZeroDivisionError")
    assert "Traceback" in console.text()


async def test_wrong_argument_names_give_error_and_tool_is_not_called(console) -> None:
    result = await call_tool(console, [Tool(record, [])], tool_call("record", {"x": 1}))
    assert result.is_error
    assert result.text.startswith("error: bad arguments for record")
    assert calls == []


async def test_missing_argument_gives_error(console) -> None:
    result = await call_tool(console, [Tool(record, [])], tool_call("record", {"b": 1}))
    assert result.is_error and calls == []


async def test_success(console) -> None:
    result = await call_tool(console, [Tool(record, [])], tool_call("record", {"a": 2, "b": 3}))
    assert not result.is_error and result.text == "5"


def test_duplicate_tool_names_make_load_tools_raise(monkeypatch) -> None:
    module = types.SimpleNamespace(new_tool=lambda: Tool(record, [ToolTag.MATHEMATICS]))
    monkeypatch.setattr(tool_registry.importlib, "import_module", lambda name: module)
    with pytest.raises(ValueError, match="record"):
        load_tools()


def test_load_tools_filters_by_tag() -> None:
    names = {tool.name for tool in load_tools([ToolTag.TEMPORAL])}
    assert names == {"get_current_date_time", "get_day_of_week"}
