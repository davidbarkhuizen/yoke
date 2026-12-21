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
    def name(self) -> str:
        return "call-tool"

    @property
    def usage(self) -> str:
        return "call-tool [tool-name] [arguments as a JSON object]"

    def _usage_error(self, problem: str) -> bool:
        display_error(self.console, f"{problem}. usage: {self.usage}, for example: {EXAMPLE}")
        return False

    async def execute(self, model: str, args: list[str]) -> bool:

        if len(args) == 0:
            return self._usage_error("no tool named")

        tool_name: str = args[0]
        arguments_text: str = " ".join(args[1:]).strip()

        try:
            arguments = json.loads(arguments_text) if arguments_text else {}
        except json.JSONDecodeError as e:
            return self._usage_error(f"arguments are not valid JSON ({e})")

        if not isinstance(arguments, dict):
            return self._usage_error("arguments must be a JSON object")

        tools: list[Tool] = load_tools()
        msg_tool_call = Message.ToolCall(function=Message.ToolCall.Function(name=tool_name, arguments=arguments))

        result: ToolResult = await call_tool(self.console, tools, msg_tool_call)
        print(result.text)

        return not result.is_error
