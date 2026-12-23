from pathlib import Path

from config import settings_for
from harness.command.abstract import AbstractHarnessCommand
from harness.run_folder import save_run
from harness.tether import prompt_and_handle_tool_calls
from harness.tool.tool_registry import load_tools
from model.model import RawPromptRequest, Tool


class QueryCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "?"

    @property
    def usage(self) -> str:
        return f"{self.command} [natural language query]"

    async def execute(self, model: str, args_text: str) -> bool:

        text: str = args_text.strip()
        if not text:
            return self.usage_error("no query")

        available_tools: list[Tool] = [tool for tool in load_tools()]

        rq = RawPromptRequest(
            system_prompt="", user_prompts=[text], tools=available_tools, settings=settings_for(self.config, model)
        )
        rsp = await prompt_and_handle_tool_calls(
            self.console, self.client, model, rq, self.config.harness.max_tool_rounds,
            show_waiting=self.config.harness.show_waiting,
        )

        await save_run(self.console, rsp, Path(self.config.folders.user) / "query")

        return not rsp.failed
