"""Every module under src/ imports, and every tool loads (finding 1)."""

import importlib
from pathlib import Path

import pytest

from harness.tool.tool_registry import load_tools

SRC = Path(__file__).resolve().parent.parent / "src"


def module_names() -> list[str]:
    names = []
    for path in sorted(SRC.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        parts = path.relative_to(SRC).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        names.append(".".join(parts))
    return names


def test_there_are_modules_to_import() -> None:
    assert "harness.tether" in module_names()


@pytest.mark.parametrize("name", module_names())
def test_module_imports(name: str) -> None:
    importlib.import_module(name)


def test_every_tool_file_loads() -> None:
    tool_files = [p for p in (SRC / "harness" / "tool" / "tools").rglob("tool.py")]
    tools = load_tools()
    assert len(tools) == len(tool_files) > 0
