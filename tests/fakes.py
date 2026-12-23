"""A fake `ollama.AsyncClient` for tests (workplan W1).

It replays scripted chat streams, records every request, and fails the way the
real client does (checked against `ollama` 0.6.5 and `httpx` 0.29.0; recheck when
the pin in requirements.txt moves):

- `chat(stream=True)` raises `httpx.ConnectError` when the stream is first read
- `chat(stream=False)`, `list()` and `ps()` raise the built-in `ConnectionError`
- any call can be told to raise an exception, for example `ollama.ResponseError`
"""

from __future__ import annotations

import asyncio
import copy
from collections import deque
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from ollama import ChatResponse, ListResponse, Message, ProcessResponse, ResponseError, ShowResponse
from ollama._types import ModelDetails


@dataclass(frozen=True)
class Wait:
    """A stream step that pauses, as a slow model does."""

    seconds: float


# One step of a scripted stream: a chunk to yield, an exception to raise there, or a pause.
StreamStep = ChatResponse | BaseException | Wait


def chunk(
    model: str,
    content: str | None = None,
    thinking: str | None = None,
    tool_calls: Sequence[Message.ToolCall] | None = None,
) -> ChatResponse:
    """One streamed chunk that is not the last."""
    return ChatResponse(
        model=model,
        done=False,
        message=Message(role="assistant", content=content or "", thinking=thinking, tool_calls=tool_calls),
    )


def done(
    model: str,
    done_reason: str | None = "stop",
    total_duration: int | None = 2_000_000_000,
    load_duration: int | None = 100_000_000,
    prompt_eval_count: int | None = 10,
    prompt_eval_duration: int | None = 500_000_000,
    eval_count: int | None = 20,
    eval_duration: int | None = 1_000_000_000,
) -> ChatResponse:
    """The last chunk of a stream, carrying the stats."""
    return ChatResponse(
        model=model,
        done=True,
        done_reason=done_reason,
        total_duration=total_duration,
        load_duration=load_duration,
        prompt_eval_count=prompt_eval_count,
        prompt_eval_duration=prompt_eval_duration,
        eval_count=eval_count,
        eval_duration=eval_duration,
        message=Message(role="assistant", content=""),
    )


def tool_call(name: str, arguments: Mapping[str, Any] | None = None) -> Message.ToolCall:
    return Message.ToolCall(function=Message.ToolCall.Function(name=name, arguments=dict(arguments or {})))


def reply(
    model: str,
    content: str = "",
    thinking: str = "",
    tool_calls: Sequence[Message.ToolCall] | None = None,
    pieces: int = 3,
) -> list[StreamStep]:
    """A whole stream: thinking, then content split into a few chunks, then tool calls, then `done`."""
    steps: list[StreamStep] = []
    if thinking:
        steps.append(chunk(model, thinking=thinking))
    if content:
        size = max(1, -(-len(content) // pieces))
        steps.extend(chunk(model, content=content[i : i + size]) for i in range(0, len(content), size))
    if tool_calls:
        steps.append(chunk(model, tool_calls=tool_calls))
    steps.append(done(model))
    return steps


def listed_model(
    name: str, size: int | None = 4_700_000_000, details: ModelDetails | None = None
) -> ListResponse.Model:
    return ListResponse.Model(
        name=name,
        model=name,
        size=size,
        details=details
        if details is not None
        else ModelDetails(format="gguf", family="qwen3", parameter_size="8B", quantization_level="Q4_K_M"),
    )


def shown_model(max_context: int | None = 262144, capabilities: Sequence[str] = ("completion", "tools", "thinking")) -> ShowResponse:
    """What `show()` returns for a model with this maximum context and these capabilities."""
    info: dict[str, Any] = {"general.architecture": "qwen35moe"}
    if max_context is not None:
        info["qwen35moe.context_length"] = max_context
    return ShowResponse(model_info=info, capabilities=list(capabilities))


def running_model(name: str, context_length: int) -> ProcessResponse.Model:
    return ProcessResponse.Model(name=name, model=name, context_length=context_length)


@dataclass
class Request:
    """One call the fake received."""

    method: str
    model: str | None = None
    messages: list[Any] = field(default_factory=list)
    tools: list[Any] = field(default_factory=list)
    stream: bool | None = None
    think: bool | str | None = None
    options: dict[str, Any] | None = None


class FakeAsyncClient:
    """Stands in for `ollama.AsyncClient`.

    - `streams`: scripted chat streams, used one per `chat` call, in order. When
      they run out, `chat` answers with an empty reply.
    - `models` / `running`: what `list()` and `ps()` return.
    - `ps_answers`: what successive `ps()` calls return, one list of running models
      per call; the last answer repeats. It takes the place of `running`.
    - `shown`: model name -> what `show()` returns; a model not in it gets a
      `ResponseError` 404, as from the server.
    - `unreachable`: every call fails as it would with no server listening.
    - `errors`: method name -> exception raised by the next call to that method.
    """

    def __init__(
        self,
        streams: Iterable[Sequence[StreamStep]] = (),
        models: Sequence[ListResponse.Model] = (),
        running: Sequence[ProcessResponse.Model] = (),
        unreachable: bool = False,
        shown: Mapping[str, ShowResponse] | None = None,
        ps_answers: Sequence[Sequence[ProcessResponse.Model]] = (),
    ):
        self.ps_answers: deque[list[ProcessResponse.Model]] = deque(list(a) for a in ps_answers)
        self.shown: dict[str, ShowResponse] = dict(shown or {})
        self.streams: deque[Sequence[StreamStep]] = deque(streams)
        self.models = list(models)
        self.running = list(running)
        self.unreachable = unreachable
        self.errors: dict[str, BaseException] = {}
        self.requests: list[Request] = []
        self.closed = False

    # -- helpers for tests ---------------------------------------------------

    def add_stream(self, steps: Sequence[StreamStep]) -> None:
        self.streams.append(steps)

    def chat_requests(self) -> list[Request]:
        return [r for r in self.requests if r.method == "chat"]

    def _raise_if_told(self, method: str) -> None:
        if method in self.errors:
            raise self.errors.pop(method)

    # -- the client's interface ----------------------------------------------

    async def chat(
        self,
        model: str = "",
        messages: Sequence[Any] | None = None,
        *,
        tools: Sequence[Any] | None = None,
        stream: bool = False,
        think: bool | str | None = None,
        options: Mapping[str, Any] | None = None,
        **_: Any,
    ) -> ChatResponse | AsyncIterator[ChatResponse]:
        self.requests.append(
            Request(
                method="chat",
                model=model,
                messages=copy.deepcopy(list(messages or [])),
                tools=list(tools or []),
                stream=stream,
                think=think,
                options=dict(options) if options is not None else None,
            )
        )
        steps: Sequence[StreamStep] = self.streams.popleft() if self.streams else reply(model)

        if not stream:
            self._raise_if_told("chat")
            if self.unreachable:
                raise ConnectionError("Failed to connect to Ollama (fake)")
            chunks = [s for s in steps if isinstance(s, ChatResponse)]
            return chunks[-1]

        # Streaming: nothing happens until the stream is read, as with the real client.
        async def generate() -> AsyncIterator[ChatResponse]:
            self._raise_if_told("chat")
            if self.unreachable:
                raise httpx.ConnectError("All connection attempts failed (fake)")
            for step in steps:
                if isinstance(step, BaseException):
                    raise step
                if isinstance(step, Wait):
                    await asyncio.sleep(step.seconds)
                    continue
                yield step

        return generate()

    async def list(self) -> ListResponse:
        self.requests.append(Request(method="list"))
        self._raise_if_told("list")
        if self.unreachable:
            raise ConnectionError("Failed to connect to Ollama (fake)")
        return ListResponse(models=self.models)

    async def ps(self) -> ProcessResponse:
        self.requests.append(Request(method="ps"))
        self._raise_if_told("ps")
        if self.unreachable:
            raise ConnectionError("Failed to connect to Ollama (fake)")
        if self.ps_answers:
            self.running = self.ps_answers.popleft() if len(self.ps_answers) > 1 else self.ps_answers[0]
        return ProcessResponse(models=self.running)

    async def show(self, model: str) -> ShowResponse:
        self.requests.append(Request(method="show", model=model))
        self._raise_if_told("show")
        if self.unreachable:
            raise ConnectionError("Failed to connect to Ollama (fake)")
        if model not in self.shown:
            raise ResponseError(f"model '{model}' not found", 404)
        return self.shown[model]

    async def close(self) -> None:
        self.closed = True
