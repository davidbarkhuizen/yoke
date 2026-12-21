from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from ollama import Message

from request_settings import RequestSettings


class ChatRole(Enum):
    USER = "user"
    SYSTEM = "system"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class ContextFile:
    path: str


@dataclass
class TextFile(ContextFile):
    text: str


@dataclass
class ExtractedTextFile(TextFile):
    """A file extracted from a model's markdown; `terminated` is False when its block never closed."""

    terminated: bool = True


class ToolTag(Enum):
    ARITHMETIC = "ARITHMETIC"
    EXTERNAL = "EXTERNAL"
    INTERNET = "INTERNET"
    LLM = "LLM"
    MATHEMATICS = "MATHEMATICS"
    QUERY = "QUERY"
    SEARCH = "SEARCH"
    TEMPORAL = "TEMPORAL"


@dataclass
class Tool:
    function: Callable
    tags: list[ToolTag]

    @property
    def name(self) -> str:
        return self.function.__name__


@dataclass
class ToolResult:
    """The outcome of one tool call. Only `text` goes to the model; `is_error` stays in the harness."""

    text: str
    is_error: bool = False


@dataclass
class RawPromptRequest:
    system_prompt: str
    user_prompts: list[str]
    tools: list[Tool]
    message_history: list[dict[str, Any]] = field(default_factory=lambda: list())
    settings: RequestSettings = field(default_factory=RequestSettings)


@dataclass
class PromptStats:
    model: str
    done_reason: str | None
    total_duration_s: float
    load_duration_s: float
    prompt_eval_count: int
    prompt_eval_duration_s: float
    eval_count: int
    eval_duration_s: float

    @property
    def tokens_in_per_second(self):
        return (self.prompt_eval_count / self.prompt_eval_duration_s) if self.prompt_eval_duration_s != 0 else 0

    @property
    def tokens_out_per_second(self):
        return (self.eval_count / self.eval_duration_s) if self.eval_duration_s != 0 else 0


@dataclass
class RawPromptResponse:
    content: str
    thinking: str
    tool_calls: list[Message.ToolCall]
    message_history: list[dict[str, str]]
    stats: PromptStats | None

    failed: bool = field(default=False)
    failure_error: str = field(default="")
    failure_stacktrace: str = field(default="")
    # The settings the request was sent with (request-settings workplan, K7).
    settings: RequestSettings = field(default_factory=RequestSettings)
