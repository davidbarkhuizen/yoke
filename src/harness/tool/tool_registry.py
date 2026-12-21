import glob
import importlib
import os
from collections import Counter
from pathlib import Path

from model.model import Tool, ToolTag


def check_unique_tool_names(tools: list[Tool]) -> None:
    duplicates = sorted(name for name, count in Counter(tool.name for tool in tools).items() if count > 1)
    if duplicates:
        raise ValueError(f"tool names must be unique; defined more than once: {', '.join(duplicates)}")


def load_tools(tags: list[ToolTag] | None = None) -> list[Tool]:

    script_dir = Path(__file__).resolve().parent
    tools_root_folder = script_dir / "tools"

    root_folder: str = str(tools_root_folder.absolute())
    tool_file_module_paths: list[str] = [
        f.replace(root_folder, "").replace("/", ".").replace(".py", "")
        for f in glob.glob(os.path.join(root_folder, "**", "tool.py"), recursive=True)
    ]

    module_root: str = "harness.tool.tools"
    all_tools = [
        importlib.import_module(f"{module_root}{module_path}").new_tool() for module_path in tool_file_module_paths
    ]

    check_unique_tool_names(all_tools)

    if not tags:
        return all_tools

    return [tool for tool in all_tools if any(tag in tags for tag in tool.tags)]
