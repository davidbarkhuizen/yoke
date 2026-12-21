from ollama import ListResponse
from rich.table import Table

from harness.command.abstract import AbstractHarnessCommand
from harness.command.model_table import model_table
from markdown.display import display_plain

# (field, heading): `name` repeats `model` and is left out (N2).
COLUMNS: list[tuple[str, str]] = [
    ("model", "model"),
    ("size", "size"),
    ("format", "format"),
    ("family", "family"),
    ("parameter_size", "params"),
    ("quantization_level", "quant"),
]

NO_MODELS: str = "no models on the server"


def list_models_table(response: ListResponse) -> Table:
    return model_table(response.models, COLUMNS, alignment="right", size_fields=["size"])


class ListModelsCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "list-models"

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        response: ListResponse = await self.client.list()
        if not response.models:
            display_plain(self.console, NO_MODELS)
        else:
            self.console.print(list_models_table(response))

        return True
