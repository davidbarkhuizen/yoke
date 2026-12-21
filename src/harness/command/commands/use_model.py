from collections.abc import Callable

from ollama import AsyncClient, ListResponse
from rich.console import Console

from config import YokeConfig, settings_for
from harness.model_check import settings_line
from harness.command.abstract import AbstractHarnessCommand, split_args
from markdown.display import display_error, display_plain


def match_model_name(requested: str, available: list[str]) -> str | None:
    """The available name `requested` refers to: itself, or `requested:latest` when it has no tag (E7)."""
    if requested in available:
        return requested
    if ":" not in requested and f"{requested}:latest" in available:
        return f"{requested}:latest"
    return None


class UseModelCommand(AbstractHarnessCommand):
    def __init__(
        self,
        config: YokeConfig,
        async_client: AsyncClient,
        console: Console,
        switch_model: Callable[[str], None],
    ):
        super().__init__(config, async_client, console)
        self._switch_model = switch_model

    @property
    def command(self) -> str:
        return "use-model"

    @property
    def usage(self) -> str:
        return f"{self.command} [model]"

    async def execute(self, model: str, args_text: str) -> bool:

        args: list[str] = split_args(args_text)
        if len(args) != 1:
            return self.usage_error("name one model")

        # If the server can't be reached, this raises and the model stays as it is.
        response: ListResponse = await self.client.list()
        available: list[str] = sorted(m.model for m in response.models if m.model)

        new_model: str | None = match_model_name(args[0], available)
        if new_model is None:
            display_error(
                self.console,
                f"no model named {args[0]}; keeping {model}. available: {', '.join(available) or 'none'}",
            )
            return False

        self._switch_model(new_model)
        display_plain(self.console, settings_line(new_model, settings_for(self.config, new_model)))
        return True
