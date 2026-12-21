from datetime import datetime
from pathlib import Path

from harness.command.abstract import AbstractHarnessCommand
from harness.task.task_logic import write_prompt_response_elements_to_disk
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

        rq = RawPromptRequest(system_prompt="", user_prompts=[text], tools=available_tools)
        rsp = await prompt_and_handle_tool_calls(
            self.console, self.client, model, rq, self.config.harness.max_tool_rounds
        )

        now: datetime = datetime.now()
        query_outputs_folder: Path = (
            Path(self.config.folders.user) / "query" / now.strftime("%Y%m%d") / now.strftime("%H%M_%S")
        )

        _ = await write_prompt_response_elements_to_disk(self.console, rsp, query_outputs_folder)

        return not rsp.failed
