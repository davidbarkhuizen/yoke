import pytest

from config import YokeConfig
from fakes import FakeAsyncClient, listed_model
from harness.command.commands.help import HelpCommand
from harness.command.commands.list_models import ListModelsCommand
from harness.command.commands.list_tasks import ListTasksCommand
from harness.command.commands.list_tools import ListToolsCommand
from harness.command.commands.ps import PSCommand
from harness.command.commands.query import QueryCommand
from harness.command.commands.use_model import UseModelCommand
from harness.command.command_logic import execute_harness_command


async def test_query_without_text_prints_usage_and_sends_nothing(console) -> None:
    client = FakeAsyncClient()
    assert await QueryCommand(YokeConfig(), client, console).execute("m", "   ") is False  # type: ignore[arg-type]
    assert "usage: ? [natural language query]" in console.text()
    assert client.requests == []


@pytest.mark.parametrize("command_type", [ListModelsCommand, ListTasksCommand, ListToolsCommand, PSCommand])
async def test_listing_commands_reject_arguments(console, command_type) -> None:
    client = FakeAsyncClient()
    command = command_type(YokeConfig(), client, console)
    assert await command.execute("m", "extra") is False
    assert f"usage: {command.command}" in console.text()
    assert client.requests == []


async def test_help_rejects_arguments(console) -> None:
    command = HelpCommand(YokeConfig(), FakeAsyncClient(), console, [])  # type: ignore[arg-type]
    assert await command.execute("m", "x") is False
    assert "usage: help" in console.text()


def use_model(console, client):
    switched: list[str] = []
    command = UseModelCommand(YokeConfig(), client, console, switched.append)
    return command, switched


async def test_use_model_unknown_name_keeps_the_current_one(console) -> None:
    command, switched = use_model(console, FakeAsyncClient(models=[listed_model("a:1"), listed_model("b:latest")]))
    assert await command.execute("cur", "nope") is False
    assert switched == []
    assert "no model named nope; keeping cur. available: a:1, b:latest" in console.text()


async def test_use_model_accepts_a_name_without_latest(console) -> None:
    command, switched = use_model(console, FakeAsyncClient(models=[listed_model("foo:latest")]))
    assert await command.execute("cur", "foo") is True
    assert switched == ["foo:latest"]


async def test_use_model_accepts_an_exact_name(console) -> None:
    command, switched = use_model(console, FakeAsyncClient(models=[listed_model("Qwen:8b")]))
    assert await command.execute("cur", "Qwen:8b") is True
    assert switched == ["Qwen:8b"]


async def test_use_model_refuses_when_the_server_is_unreachable(console) -> None:
    command, switched = use_model(console, FakeAsyncClient(unreachable=True))
    assert await execute_harness_command(console, "cur", command, "foo") is False
    assert switched == []
    assert "error: cannot reach ollama at localhost:11434" in console.text()


async def test_use_model_needs_one_name(console) -> None:
    command, switched = use_model(console, FakeAsyncClient())
    assert await command.execute("cur", "") is False
    assert await command.execute("cur", "a b") is False
    assert "usage: use-model [model]" in console.text()


def test_every_usage_starts_with_the_command(console) -> None:
    from harness.command.commands.call_tool import CallToolCommand
    from harness.command.commands.dialog import DialogCommand
    from harness.command.commands.task import TaskCommand

    config, client = YokeConfig(), FakeAsyncClient()
    commands = [
        t(config, client, console)  # type: ignore[arg-type]
        for t in [ListModelsCommand, ListTasksCommand, ListToolsCommand, PSCommand, QueryCommand, CallToolCommand,
                  DialogCommand, TaskCommand]
    ]
    commands += [HelpCommand(config, client, console, []), UseModelCommand(config, client, console, print)]  # type: ignore[arg-type]
    for command in commands:
        assert command.usage.startswith(command.command)
        assert not hasattr(command, "name")
