import os
from pathlib import Path

import aiofiles


def safe_child_path(root: Path, relative: str) -> Path | None:
    """The resolved path of `relative` under `root`, or None if it would land anywhere else.

    Refused: an empty or absolute path, one containing a NUL, one that resolves outside
    `root` (through `..` or a symlink), and one that resolves to `root` itself.
    """
    if relative == "" or "\x00" in relative or Path(relative).is_absolute():
        return None

    root_resolved: Path = root.resolve()
    candidate: Path = (root / relative).resolve()
    if candidate == root_resolved or not candidate.is_relative_to(root_resolved):
        return None

    return candidate


async def read_binary_file_async(file_path: Path) -> bytes:
    async with aiofiles.open(file_path, mode="rb") as file:
        return await file.read()


async def read_text_file_async(file_path: Path):
    content: str = ""
    async with aiofiles.open(file_path, mode="tr") as file:
        content = await file.read()
    return content


async def write_text_file_async(file_path: Path, text: str):
    os.makedirs(file_path.parent, exist_ok=True)
    async with aiofiles.open(file_path, mode="tw") as file:
        await file.write(text)


async def write_lines_to_text_file_async(file_path: Path, lines: list[str]):
    return await write_text_file_async(file_path, "\n".join(lines))
