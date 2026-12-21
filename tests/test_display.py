"""Every error display goes through display_error (finding 26, D10).

Walks the sources with `ast`: no call to `print` or `display_text_as_markdown` may be
passed a string that starts with "error". Error *results* sent to the model (W3)
are not displays and are not affected.
"""

import ast
from pathlib import Path

from markdown.display import RULE_WIDTH, display_error, rule

SRC = Path(__file__).resolve().parent.parent / "src"
CHECKED_CALLS = {"print", "display_text_as_markdown"}


def leading_text(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr) and node.values:
        return leading_text(node.values[0])
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return leading_text(node.left)
    return None


def call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def hand_made_error_displays() -> list[str]:
    found = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(node, ast.Call) and call_name(node) in CHECKED_CALLS:
                for arg in node.args:
                    text = leading_text(arg)
                    if text is not None and text.lstrip("*_ ").lower().startswith("error"):
                        found.append(f"{path.relative_to(SRC)}:{node.lineno}")
    return found


def test_no_hand_made_error_displays() -> None:
    assert hand_made_error_displays() == []


def test_the_check_finds_one() -> None:
    tree = ast.parse('display_text_as_markdown(console, f"**error: {x}**")\nprint("error here")')
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert [leading_text(c.args[-1]) for c in calls] == ["**error: ", "error here"]


def test_display_error_format(console) -> None:
    display_error(console, "it [broke] *badly*")
    assert console.text() == "error: it [broke] *badly*\n"


def test_rules_are_one_width() -> None:
    assert {len(rule(c)) for c in ["-", "=", "-="]} == {RULE_WIDTH}
