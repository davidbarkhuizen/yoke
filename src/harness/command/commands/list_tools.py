from harness.command.abstract import AbstractHarnessCommand
from harness.tool.tool_registry import load_tools
from markdown.display import display_text_as_markdown
from markdown.render import dict_list_to_markdown_table


class ListToolsCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "list-tools"

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        tool_dicts = [{"tool": tool.name} for tool in load_tools()]
        tool_dicts = sorted(tool_dicts, key=lambda d: d["tool"])

        display_text_as_markdown(self.console, dict_list_to_markdown_table(tool_dicts, alignment="right"))

        return True
