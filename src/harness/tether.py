from typing import Any, Callable

from ollama import AsyncClient, ChatResponse, Message

from harness import raw_log
from harness.model_check import check_request
from harness.tool.tool_logic import call_tool
from markdown.display import RESPONSE_RULE, display_error, rule
from model.model import ChatRole, PromptStats, RawPromptRequest, RawPromptResponse, ToolResult


def new_async_ollama_client(host: str, port: int) -> AsyncClient:
    return AsyncClient(host=f"http://{host}:{port}")


def new_message(
    role: ChatRole, content: str, tool_calls: list[Message.ToolCall] | None = None, tool_name: str | None = None
) -> dict[str, Any]:
    core: dict[str, Any] = {"content": content, "role": role.value}

    if tool_calls is not None and len(tool_calls) > 0:
        core["tool_calls"] = tool_calls

    if tool_name is not None and len(tool_name) > 0:
        core["tool_name"] = tool_name

    return core


def _count(value: int | None) -> int:
    return int(value) if value is not None else 0


def _seconds(nanoseconds: int | None) -> float:
    return nanoseconds / 1e9 if nanoseconds else 0.0


def prompt_stats_from_chat_response(model: str, chat_response: ChatResponse) -> PromptStats:
    """The stats of a request, from its final chunk. A field that is missing or None counts as 0."""
    return PromptStats(
        model=model,
        done_reason=chat_response.get("done_reason", None),
        total_duration_s=_seconds(chat_response.get("total_duration", None)),
        load_duration_s=_seconds(chat_response.get("load_duration", None)),
        prompt_eval_count=_count(chat_response.get("prompt_eval_count", None)),
        prompt_eval_duration_s=_seconds(chat_response.get("prompt_eval_duration", None)),
        eval_count=_count(chat_response.get("eval_count", None)),
        eval_duration_s=_seconds(chat_response.get("eval_duration", None)),
    )


async def prompt(
    console, client: AsyncClient, model: str, rq: RawPromptRequest, tool_round: int = 0
) -> RawPromptResponse:

    # system_prompt_length: int = len(rq.system_prompt)
    # user_prompt_length: int = sum([len(text) for text in rq.user_prompts])
    # total_prompt_length: int = system_prompt_length + user_prompt_length

    msg_history: list[dict[str, Any]] = [*rq.message_history]

    if len(rq.system_prompt) > 0:
        msg_history.append(new_message(ChatRole.SYSTEM, rq.system_prompt))

    user_messages = [new_message(ChatRole.USER, user_prompt) for user_prompt in rq.user_prompts]
    msg_history.extend(user_messages)

    # -------------------------------------------------

    rsp_content_text: str = ""
    rsp_thinking_text: str = ""
    rsp_tool_calls: list[Message.ToolCall] = list()
    rsp_stats: PromptStats | None = None

    chat_responses: list[ChatResponse] = list()

    def new_raw_prompt_response(
        failure_error: str | None = None, failure_stacktrace: str | None = None
    ) -> RawPromptResponse:

        msg_history.append(
            new_message(
                role=ChatRole.ASSISTANT,
                content=rsp_content_text,
                tool_calls=rsp_tool_calls,
            )
        )

        return RawPromptResponse(
            content=rsp_content_text,
            thinking=rsp_thinking_text,
            stats=rsp_stats,
            message_history=msg_history,
            tool_calls=rsp_tool_calls,
            failed=True if failure_error is not None else False,
            failure_error=failure_error if failure_error is not None else "",
            failure_stacktrace=failure_stacktrace if failure_stacktrace is not None else "",
            settings=rq.settings,
        )

    tools: list[Callable] = [tool.function for tool in rq.tools]
    failure: BaseException | None = None
    try:
        stream = await client.chat(
            model=model,
            messages=msg_history,
            tools=tools,
            stream=True,
            think=rq.settings.think,
            options=rq.settings.chat_options(),
        )
        async for chat_response in stream:
            chat_responses.append(chat_response)

            responding_model: str | None = chat_response.model
            if responding_model and responding_model != model:
                raise ValueError(
                    f"response model mismatch. requested a response from {model}, but actually received one from {responding_model}"
                )

            message = chat_response.get("message", None)
            if message is None:
                continue

            thinking: str | None = message.get("thinking", None)
            if thinking:
                rsp_thinking_text += thinking
                print(thinking, end="", flush=True)

            content: str = message.get("content", None)
            if content is not None and content != "":
                if len(rsp_content_text) == 0:
                    print()
                    print(rule(RESPONSE_RULE))
                rsp_content_text += content
                print(content, end="", flush=True)

            tool_calls = message.get("tool_calls", None)
            if tool_calls is not None and len(tool_calls) > 0:
                rsp_tool_calls.extend(tool_calls)

            if chat_response.get("done", False):
                rsp_stats = prompt_stats_from_chat_response(model, chat_response)

    except BaseException as e:
        # Connection and server errors go on to the one handler, execute_harness_command.
        failure = e
        raise

    finally:
        raw_log.write(model, tool_round, chat_responses, failure, rq.settings)

    if len(rsp_content_text) != 0:
        print()
        print(rule(RESPONSE_RULE))

    if rsp_stats:
        print(
            f"{rsp_stats.prompt_eval_count} prompt tokens evaluated in {rsp_stats.prompt_eval_duration_s:.2f} seconds => {rsp_stats.tokens_in_per_second:.1f} tokens per second"
        )
        print(
            f"{rsp_stats.eval_count} tokens generated in {rsp_stats.eval_duration_s:.2f} seconds => {rsp_stats.tokens_out_per_second:.1f} tokens per second"
        )

    return new_raw_prompt_response()


def tool_round_limit_error(max_tool_rounds: int) -> str:
    return f"tool round limit ({max_tool_rounds}) reached"


def tool_message(tool_call: Message.ToolCall, text: str) -> dict[str, Any]:
    return new_message(role=ChatRole.TOOL, tool_name=tool_call.function.name, content=text)


async def prompt_and_handle_tool_calls(
    console, client: AsyncClient, model: str, rq: RawPromptRequest, max_tool_rounds: int
) -> RawPromptResponse:
    """Prompt, run the tools the model asks for, and prompt again, for at most `max_tool_rounds` rounds.

    At the cap, every pending tool call is answered with an error, and one last request
    goes out with no tools, so the model answers from what it has and the history stays
    consistent (every tool call answered). That response is marked failed.
    """

    await check_request(console, client, model, rq.settings)
    rsp: RawPromptResponse = await prompt(console, client, model, rq)

    rounds: int = 0
    while len(rsp.tool_calls) > 0 and not rsp.failed:
        message_history: list[dict[str, Any]] = list(rsp.message_history)

        if rounds >= max_tool_rounds:
            limit_error: str = tool_round_limit_error(max_tool_rounds)
            display_error(console, limit_error)
            message_history.extend(tool_message(tc, f"error: {limit_error}") for tc in rsp.tool_calls)

            rsp = await prompt(
                console,
                client,
                model,
                RawPromptRequest(
                    system_prompt="",
                    user_prompts=[],
                    tools=[],
                    message_history=message_history,
                    settings=rq.settings,
                ),
                tool_round=rounds + 1,
            )
            # The model was offered no tools; any call it makes anyway is answered too.
            rsp.message_history.extend(tool_message(tc, f"error: {limit_error}") for tc in rsp.tool_calls)
            rsp.tool_calls = []
            if not rsp.failed:
                rsp.failed = True
                rsp.failure_error = limit_error
            return rsp

        for tool_call in rsp.tool_calls:
            result: ToolResult = await call_tool(console, rq.tools, tool_call)
            message_history.append(tool_message(tool_call, result.text))
        rounds += 1

        rsp = await prompt(
            console,
            client,
            model,
            RawPromptRequest(
                system_prompt="",
                user_prompts=[],
                tools=rq.tools,
                message_history=message_history,
                settings=rq.settings,
            ),
            tool_round=rounds,
        )

    return rsp
