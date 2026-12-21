"""Request settings from config and task files (request-settings workplan, R1)."""

import json
from pathlib import Path

import pytest

from config import YokeConfig, settings_for
from entrypoint import main
from fakes import FakeAsyncClient, reply, tool_call
from harness.command.commands.dialog import DialogCommand
from harness.command.commands.query import QueryCommand
from harness.task.task_logic import execute_task
from harness.tether import prompt_and_handle_tool_calls
from model.model import RawPromptRequest, Tool
from request_settings import RequestSettings, SettingsError, request_settings_from_dict

M = "m"


def config_with(models: dict) -> YokeConfig:
    return YokeConfig(models={k: RequestSettings(**v) for k, v in models.items()})


# -- merging (K1) ---------------------------------------------------------------


def test_default_entry_alone() -> None:
    config = config_with({"*": {"num_ctx": 8192}})
    assert settings_for(config, "anything") == RequestSettings(num_ctx=8192)


def test_model_entry_over_default_field_by_field() -> None:
    config = config_with(
        {"*": {"num_ctx": 8192, "think": False, "options": {"temperature": 0.5, "top_k": 20}},
         "a:1": {"think": True, "options": {"temperature": 0.9}}}
    )
    assert settings_for(config, "a:1") == RequestSettings(
        num_ctx=8192, think=True, options={"temperature": 0.9, "top_k": 20}
    )


def test_latest_fallback_both_ways() -> None:
    config = config_with({"*": {}, "foo:latest": {"num_ctx": 1}, "bar": {"num_ctx": 2}})
    assert settings_for(config, "foo").num_ctx == 1
    assert settings_for(config, "bar:latest").num_ctx == 2
    assert settings_for(config, "foo:7b").num_ctx is None


def test_no_entries_at_all() -> None:
    assert settings_for(config_with({}), M) == RequestSettings()


def test_shipped_default_sets_nothing() -> None:
    assert settings_for(YokeConfig(), YokeConfig().ollama.default_model).is_empty()


# -- what is sent -----------------------------------------------------------------


def test_chat_options_merge_num_ctx_into_options() -> None:
    assert RequestSettings(num_ctx=4, options={"min_p": 0.1}).chat_options() == {"min_p": 0.1, "num_ctx": 4}
    assert RequestSettings().chat_options() is None


async def test_nothing_set_sends_neither_think_nor_options(console) -> None:
    client = FakeAsyncClient(streams=[reply(M, content="x")])
    rq = RawPromptRequest(system_prompt="", user_prompts=["q"], tools=[])
    await prompt_and_handle_tool_calls(console, client, M, rq, max_tool_rounds=3)
    (request,) = client.chat_requests()
    assert request.think is None and request.options is None


async def echo(text: str) -> str:
    """echoes

    Args:
        text: the text
    """
    return text


async def test_every_round_and_the_capped_request_carry_the_settings(console) -> None:
    settings = RequestSettings(num_ctx=16384, think=False, options={"temperature": 0.2})
    client = FakeAsyncClient(
        streams=[reply(M, tool_calls=[tool_call("echo", {"text": "x"})]) for _ in range(3)] + [reply(M, content="y")]
    )
    rq = RawPromptRequest(system_prompt="", user_prompts=["q"], tools=[Tool(echo, [])], settings=settings)
    rsp = await prompt_and_handle_tool_calls(console, client, M, rq, max_tool_rounds=2)
    assert rsp.failed  # capped
    chats = client.chat_requests()
    assert len(chats) == 4
    assert all(c.think is False and c.options == {"temperature": 0.2, "num_ctx": 16384} for c in chats)


async def test_query_and_dialog_send_the_models_settings(console, workdir, monkeypatch) -> None:
    import builtins

    config = config_with({"*": {"think": False}, M: {"num_ctx": 2048}})
    client = FakeAsyncClient(streams=[reply(M, content="a"), reply(M, content="b")])
    assert await QueryCommand(config, client, console).execute(M, "hi")  # type: ignore[arg-type]
    lines = iter(["hello", "!exit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(lines))
    assert await DialogCommand(config, client, console).execute(M, "")  # type: ignore[arg-type]
    assert [(c.think, c.options) for c in client.chat_requests()] == [(False, {"num_ctx": 2048})] * 2


async def test_think_false_without_thinking_writes_no_thinking_file(console, workdir) -> None:
    config = config_with({"*": {"think": False}})
    client = FakeAsyncClient(streams=[reply(M, content="plain")])
    assert await QueryCommand(config, client, console).execute(M, "hi")  # type: ignore[arg-type]
    (run,) = [p.parent for p in (workdir / "user/query").rglob("output.md")]
    assert not (run / "thinking.md").exists()


# -- checks at load (K2, K5) ------------------------------------------------------------


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"num_ctx": 0}, "num_ctx must be a positive integer"),
        ({"num_ctx": True}, "num_ctx must be a positive integer"),
        ({"num_ctx": 1.5}, "num_ctx"),
        ({"think": "max"}, "think must be true, false or one of low, medium, high"),
        ({"think": 1}, "think"),
        ({"options": {"num_ctx": 4}}, "set num_ctx as its own field"),
        ({"options": []}, "options"),
    ],
)
def test_invalid_settings_are_refused(entry, message) -> None:
    with pytest.raises(SettingsError, match=message):
        request_settings_from_dict(entry, "here")


def test_unknown_option_warns_and_known_ones_do_not() -> None:
    settings, warnings = request_settings_from_dict(
        {"options": {"temprature": 1, "temperature": 1, "min_p": 0.1, "draft_num_predict": 2}}, "here"
    )
    assert settings.options["temprature"] == 1
    assert warnings == ["here: unknown option temprature; the server will ignore it if it doesn't know it either"]


def test_invalid_model_entry_in_config_exits_2(workdir: Path, capsys) -> None:
    (workdir / "c.json").write_text(json.dumps({"models": {"*": {}, "m": {"num_ctx": -1}}}))
    assert main(["--config", "c.json"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("c.json is invalid: models['m']: num_ctx must be a positive integer")
    assert err.count("\n") == 1


def test_unknown_option_in_config_warns_and_starts(workdir: Path, capsys, monkeypatch) -> None:
    import entrypoint

    async def fake_yoke(config) -> None:
        pass

    monkeypatch.setattr(entrypoint, "yoke", fake_yoke)
    (workdir / "c.json").write_text(json.dumps({"models": {"*": {"options": {"temprature": 1}}}}))
    assert main(["--config", "c.json"]) == 0
    assert "warning: c.json: models['*']: unknown option temprature" in capsys.readouterr().err


# -- task settings (K10) ------------------------------------------------------------------


def make_task(workdir: Path, settings: str | None) -> None:
    (workdir / "system/task/t").mkdir(parents=True)
    (workdir / "system/task/t/system.md").write_text("sys")
    if settings is not None:
        (workdir / "system/task/t/settings.json").write_text(settings)
    (workdir / "user/task/spec").mkdir(parents=True)
    (workdir / "user/task/spec/specification.md").write_text("spec")


async def run_task(workdir: Path, console, config: YokeConfig, settings: str | None):
    make_task(workdir, settings)
    client = FakeAsyncClient(streams=[reply(M, content="out")])
    rsp = await execute_task(config, client, console, M, "t", "spec")  # type: ignore[arg-type]
    return rsp, client


async def test_task_settings_override_the_models_field_by_field(workdir, console) -> None:
    config = config_with({"*": {"num_ctx": 8192, "think": True, "options": {"temperature": 0.6}}})
    rsp, client = await run_task(workdir, console, config, json.dumps({"think": False, "options": {"top_k": 5}}))
    assert rsp is not None
    (request,) = client.chat_requests()
    assert request.think is False
    assert request.options == {"temperature": 0.6, "top_k": 5, "num_ctx": 8192}


async def test_task_without_a_settings_file_sends_the_models(workdir, console) -> None:
    config = config_with({"*": {"num_ctx": 8192}})
    rsp, client = await run_task(workdir, console, config, None)
    (request,) = client.chat_requests()
    assert request.options == {"num_ctx": 8192} and request.think is None


@pytest.mark.parametrize("bad", ["{ not json", json.dumps({"num_ctx": "big"}), json.dumps([1])])
async def test_bad_task_file_stops_only_that_task(workdir, console, bad) -> None:
    rsp, client = await run_task(workdir, console, YokeConfig(), bad)
    assert rsp is None
    assert client.chat_requests() == []
    errors = [line for line in console.text().splitlines() if line.startswith("error: ")]
    assert len(errors) == 1 and "settings.json" in errors[0]


async def test_queries_never_read_task_files(workdir, console) -> None:
    make_task(workdir, json.dumps({"think": False}))
    client = FakeAsyncClient(streams=[reply(M, content="a")])
    assert await QueryCommand(YokeConfig(), client, console).execute(M, "hi")  # type: ignore[arg-type]
    assert client.chat_requests()[0].think is None
