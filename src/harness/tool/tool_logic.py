import inspect
import traceback
from collections.abc import Mapping

from ollama import Message

from markdown.display import TOOL_RULE, display_error, display_plain, display_rule, display_text_as_markdown
from markdown.render import dict_list_to_markdown_table
from model.model import Tool, ToolResult


def _error(console, message: str) -> ToolResult:
    display_error(console, message)
    return ToolResult(text=f"error: {message}", is_error=True)


async def call_tool(console, tools: list[Tool], tool_call: Message.ToolCall) -> ToolResult:
    """Run one tool call. Never raises for anything the model can send: failures come back as an error result."""

    target_tool_name: str = tool_call.function.name
    tool_call_arguments = tool_call.function.arguments
    if tool_call_arguments is None:
        tool_call_arguments = {}

    display_rule(console, TOOL_RULE)
    display_text_as_markdown(console, f"**{target_tool_name}**")

    if not isinstance(tool_call_arguments, Mapping):
        return _error(console, f"arguments for {target_tool_name} must be an object, got {tool_call_arguments!r}")

    if len(tool_call_arguments.keys()) > 0:
        display_text_as_markdown(console, dict_list_to_markdown_table([dict(tool_call_arguments)]))

    matching_tools = [tool for tool in tools if tool.name == target_tool_name]
    if len(matching_tools) == 0:
        available: str = ", ".join(sorted(tool.name for tool in tools)) or "none"
        return _error(console, f"no tool named {target_tool_name}; available: {available}")

    tool_fn = matching_tools[0].function

    try:
        inspect.signature(tool_fn).bind(**tool_call_arguments)
    except TypeError as e:
        return _error(console, f"bad arguments for {target_tool_name}: {e}")

    try:
        tool_call_result = await tool_fn(**tool_call_arguments)
    except Exception as e:
        display_plain(console, traceback.format_exc())
        return _error(console, f"{target_tool_name} failed: {type(e).__name__}: {e}")

    text: str = tool_call_result if isinstance(tool_call_result, str) else str(tool_call_result)

    display_plain(console, f"-> {text}")
    display_rule(console, TOOL_RULE)

    return ToolResult(text=text)
