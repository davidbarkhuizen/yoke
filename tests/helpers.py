"""Small helpers shared by tests."""

from typing import Any

from model.model import ChatRole


def unanswered_tool_calls(messages: list[Any]) -> list[str]:
    """Names of tool calls in assistant messages that no following tool message answers."""
    missing: list[str] = []
    for i, message in enumerate(messages):
        if message.get("role") != ChatRole.ASSISTANT.value:
            continue
        calls = message.get("tool_calls") or []
        answers = []
        for later in messages[i + 1 :]:
            if later.get("role") != ChatRole.TOOL.value:
                break
            answers.append(later)
        missing.extend(call.function.name for call in calls[len(answers) :])
    return missing
