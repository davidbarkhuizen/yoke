from rich.console import Console
from rich.markdown import Markdown

RULE_WIDTH: int = 80
RESPONSE_RULE: str = "-"
"""Around a model's streamed response."""
COMMAND_RULE: str = "="
"""After each harness command."""
TOOL_RULE: str = "-="
# Above the model's thinking, as it streams (small-fixes workplan, N4).
THINKING_RULE: str = "~"
"""Around a tool call."""


def new_markdown_console() -> Console:
    return Console()


def rule(char: str = RESPONSE_RULE) -> str:
    """A separator line, `RULE_WIDTH` wide, made of `char` repeated."""
    return (char * RULE_WIDTH)[:RULE_WIDTH]


def display_text_as_markdown(console: Console, text: str):
    console.print(Markdown(text))


def display_plain(console: Console, text: str):
    """Show text as it is, with no markdown or markup."""
    console.print(text, markup=False, highlight=False)


def display_error(console: Console, message: str):
    """Show an error as one plain line, `error: <message>`."""
    display_plain(console, f"error: {message}")


def display_rule(console: Console, char: str = RESPONSE_RULE):
    display_plain(console, rule(char))
