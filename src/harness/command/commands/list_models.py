from ollama import ListResponse

from harness.command.abstract import AbstractHarnessCommand
from harness.command.model_table import model_table
from markdown.display import display_text_as_markdown

EXCLUDE: list[str] = ["modified_at", "parent_model", "families", "digest"]
KEY_MAP: dict[str, str] = {"quantization_level": "quant", "parameter_size": "params"}


def list_models_table(response: ListResponse) -> str:
    return model_table(
        response.models, EXCLUDE, KEY_MAP, alignment="right", size_fields=["size"], column_order=["model"]
    )


class ListModelsCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "list-models"

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        response: ListResponse = await self.client.list()
        display_text_as_markdown(self.console, list_models_table(response))

        return True
