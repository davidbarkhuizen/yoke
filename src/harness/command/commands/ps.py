from ollama import ProcessResponse
from rich.table import Table

from harness.command.abstract import AbstractHarnessCommand
from harness.command.model_table import model_table
from markdown.display import display_plain

# (field, heading): `name` repeats `model` and is left out; `until` is when the server unloads the model (N2).
COLUMNS: list[tuple[str, str]] = [
    ("model", "model"),
    ("context_length", "context"),
    ("parameter_size", "params"),
    ("quantization_level", "quant"),
    ("size", "size"),
    ("size_vram", "vram"),
    ("expires_at", "until"),
]

NO_MODELS_LOADED: str = "no models loaded"


def ps_table(response: ProcessResponse) -> Table:
    return model_table(response.models, COLUMNS, alignment="center", size_fields=["size", "size_vram"])


class PSCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "ps"

    async def execute(self, model: str, args_text: str) -> bool:
        if args_text.strip():
            return self.usage_error("takes no arguments")

        response: ProcessResponse = await self.client.ps()
        if not response.models:
            display_plain(self.console, NO_MODELS_LOADED)
        else:
            self.console.print(ps_table(response))

        return True
