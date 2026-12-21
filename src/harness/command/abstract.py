from __future__ import annotations

from abc import ABC, abstractmethod

from ollama import AsyncClient
from rich.console import Console

from config import YokeConfig
from markdown.display import display_error


def split_args(args_text: str) -> list[str]:
    """The words of a command's arguments, for commands that take words."""
    return args_text.split()


class AbstractHarnessCommand(ABC):
    def __init__(
        self,
        config: YokeConfig,
        async_client: AsyncClient,
        console: Console,
    ):
        self.config: YokeConfig = config
        self.client: AsyncClient = async_client
        self.console: Console = console

    @property
    @abstractmethod
    def command(self) -> str:
        raise NotImplementedError()

    @property
    def usage(self) -> str:
        return self.command

    def usage_error(self, problem: str | None = None) -> bool:
        """Show the usage line, after what was wrong if given. Returns False, for `return self.usage_error(...)`."""
        display_error(self.console, f"{problem}. usage: {self.usage}" if problem else f"usage: {self.usage}")
        return False

    @abstractmethod
    async def execute(self, model: str, args_text: str) -> bool:
        """Run the command. `args_text` is the rest of the input line after the command name, as typed."""
        raise NotImplementedError()
