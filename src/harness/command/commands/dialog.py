from datetime import datetime
from pathlib import Path
from typing import Any

from harness.command.abstract import AbstractHarnessCommand
from harness.interrupt import CANCELLED, read_line, run_interruptible
from harness.task.task_logic import write_prompt_response_elements_to_disk
from harness.tether import prompt_and_handle_tool_calls
from harness.tool.tool_registry import load_tools
from model.model import RawPromptRequest, RawPromptResponse, Tool, ToolTag


class DialogCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "dialog"

    async def _turn(
        self, model: str, utterance: str, tools: list[Tool], history: list[dict[str, Any]]
    ) -> RawPromptResponse:
        rq = RawPromptRequest(system_prompt="", user_prompts=[utterance], tools=tools, message_history=history)
        rsp = await prompt_and_handle_tool_calls(
            self.console, self.client, model, rq, self.config.harness.max_tool_rounds
        )

        now: datetime = datetime.now()
        query_outputs_folder: Path = (
            Path(self.config.folders.user) / "query" / now.strftime("%Y%m%d") / now.strftime("%H%M_%S")
        )

        _ = await write_prompt_response_elements_to_disk(self.console, rsp, query_outputs_folder)
        return rsp

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        tools: list[Tool] = load_tools([ToolTag.LLM, ToolTag.TEMPORAL])

        message_history: list[dict[str, Any]] = []

        print("enter '!exit' or press Ctrl-D to end dialogue")
        print("enter '!new' to start a new dialogue")
        print(f"tools: {', '.join([tool.name for tool in tools])}")
        while True:
            try:
                utterance: str = read_line("> ").strip()
            except KeyboardInterrupt:
                print()
                continue
            except EOFError:
                print()
                break

            if len(utterance) == 0:
                continue
            if utterance.lower() == "!exit":
                break
            if utterance.lower() == "!new":
                message_history.clear()
                continue

            rsp = await run_interruptible(self._turn(model, utterance, tools, message_history))
            if rsp is CANCELLED:
                # The turn is dropped; the history stays as it was before it.
                self.console.print("cancelled", markup=False, highlight=False)
                continue

            message_history.clear()
            message_history.extend(rsp.message_history)

        return True
