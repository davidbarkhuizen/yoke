from collections.abc import Callable

from ollama import AsyncClient
from rich.console import Console

from config import YokeConfig, settings_for
from harness.command.abstract import AbstractHarnessCommand
from harness.model_check import settings_line
from harness.command.command_logic import execute_harness_command
from harness.command.commands.call_tool import CallToolCommand
from harness.command.commands.dialog import DialogCommand
from harness.command.commands.help import HelpCommand
from harness.command.commands.list_models import ListModelsCommand
from harness.command.commands.list_tasks import ListTasksCommand
from harness.command.commands.list_tools import ListToolsCommand
from harness.command.commands.ps import PSCommand
from harness.command.commands.query import QueryCommand
from harness.command.commands.task import TaskCommand
from harness.command.commands.use_model import UseModelCommand
from harness import raw_log
from harness.interrupt import read_line, run_interruptible
from harness.tether import new_async_ollama_client
from markdown.display import display_error, display_plain, new_markdown_console


def parse_command_line(line: str) -> tuple[str, str] | None:
    """Split an input line into the command name, lowercased for matching, and the rest of the line as typed (W15)."""
    parts: list[str] = line.strip().split(maxsplit=1)
    if len(parts) == 0:
        return None
    return parts[0].lower(), parts[1] if len(parts) > 1 else ""


async def runloop(
    console, get_model: Callable[[], str], match_harness_command: Callable[[str], AbstractHarnessCommand | None]
):
    """Read commands until `exit`, `quit` or Ctrl-D. Ctrl-C at the prompt clears the line (W16)."""
    while True:
        try:
            line: str = read_line(f"\n{get_model()} > ")
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            print()
            return

        parsed = parse_command_line(line)
        if parsed is None:
            continue
        command_name, args_text = parsed
        if command_name in ["exit", "quit"]:
            return

        command: AbstractHarnessCommand | None = match_harness_command(command_name)
        if command is None:
            continue

        # The command runs as its own task, which Ctrl-C cancels; execute_harness_command reports it.
        await run_interruptible(execute_harness_command(console, get_model(), command, args_text))


async def harness_llm(client: AsyncClient, config: YokeConfig):
    raw_log.configure(config.log.root_folder)
    _console: Console = new_markdown_console()
    _model = config.ollama.default_model

    def get_model() -> str:
        return _model

    def switch_model(model: str) -> None:
        nonlocal _model
        _model = model

    harness_commands: list[AbstractHarnessCommand] = list()

    def register_harness_commands():
        harness_commands.extend(
            [
                T_HarnessCommand(config, client, _console)
                for T_HarnessCommand in [
                    ListModelsCommand,
                    QueryCommand,
                    TaskCommand,
                    PSCommand,
                    ListTasksCommand,
                    ListToolsCommand,
                    DialogCommand,
                    CallToolCommand,
                ]
            ]
        )

        harness_commands.append(HelpCommand(config, client, _console, harness_commands))
        harness_commands.append(UseModelCommand(config, client, _console, switch_model))

    def match_harness_command(command_name: str) -> AbstractHarnessCommand | None:
        matching_commands = [cmd for cmd in harness_commands if cmd.command == command_name]
        if len(matching_commands) == 0:
            display_error(_console, f"unknown command {command_name}; type help for the list")
            return None

        if len(matching_commands) > 1:
            display_error(_console, f"more than one command is named {command_name}")
            return None

        return matching_commands[0]

    register_harness_commands()

    help_command: AbstractHarnessCommand | None = match_harness_command("help")
    if help_command is None:
        raise ValueError("cannot locate help command")
    await execute_harness_command(_console, _model, help_command, "")
    display_plain(_console, settings_line(_model, settings_for(config, _model)))

    await runloop(_console, get_model, match_harness_command)


async def yoke(config: YokeConfig):
    client = new_async_ollama_client(config.ollama.host, config.ollama.port)
    try:
        await harness_llm(client, config)
    finally:
        await client.close()
