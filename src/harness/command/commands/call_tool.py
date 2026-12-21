import json

from ollama import Message

from harness.command.abstract import AbstractHarnessCommand
from harness.tool.tool_logic import call_tool
from harness.tool.tool_registry import load_tools
from markdown.display import display_error
from model.model import Tool, ToolResult

EXAMPLE: str = 'call-tool divide {"dividend": 1, "divisor": 4}'


class CallToolCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "call-tool"

    @property
    def usage(self) -> str:
        return f"{self.command} [tool-name] [arguments as a JSON object]"

    def usage_error(self, problem: str | None = None) -> bool:
        lead: str = f"{problem}. " if problem else ""
        display_error(self.console, f"{lead}usage: {self.usage}, for example: {EXAMPLE}")
        return False

    async def execute(self, model: str, args_text: str) -> bool:

        parts: list[str] = args_text.strip().split(maxsplit=1)
        if len(parts) == 0:
            return self.usage_error("no tool named")

        tool_name: str = parts[0]
        arguments_text: str = parts[1] if len(parts) > 1 else ""

        try:
            arguments = json.loads(arguments_text) if arguments_text else {}
        except json.JSONDecodeError as e:
            return self.usage_error(f"arguments are not valid JSON ({e})")

        if not isinstance(arguments, dict):
            return self.usage_error("arguments must be a JSON object")

        tools: list[Tool] = load_tools()
        msg_tool_call = Message.ToolCall(function=Message.ToolCall.Function(name=tool_name, arguments=arguments))

        # call_tool shows the result, or the error, itself.
        result: ToolResult = await call_tool(self.console, tools, msg_tool_call)

        return not result.is_error
