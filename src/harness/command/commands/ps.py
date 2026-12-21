from ollama import ProcessResponse

from harness.command.abstract import AbstractHarnessCommand
from harness.command.model_table import model_table
from markdown.display import display_text_as_markdown

EXCLUDE: list[str] = ["modified_at", "parent_model", "families", "digest", "family", "format", "expires_at"]


def ps_table(response: ProcessResponse) -> str:
    return model_table(response.models, EXCLUDE, key_map={}, alignment="center", size_fields=["size", "size_vram"])


class PSCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "ps"

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        response: ProcessResponse = await self.client.ps()
        display_text_as_markdown(self.console, ps_table(response))

        return True
