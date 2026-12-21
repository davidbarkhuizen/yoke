import json
from dataclasses import asdict
import os
import traceback
from datetime import datetime
from pathlib import Path
from types import FunctionType

from ollama import Message

from common.file_utils import safe_child_path, write_text_file_async
from markdown.display import display_error, display_plain, display_text_as_markdown
from markdown.parse import extract_embedded_text_files_from_markdown
from model.model import ExtractedTextFile, RawPromptResponse

MAX_RUNS_PER_SECOND: int = 99


def new_run_folder(root: Path, now: datetime | None = None) -> Path:
    """Create and return a new, empty run folder, `root/YYYYMMDD/HHMMSS` (W7).

    If that folder exists, `HHMMSS-02`, `HHMMSS-03`, ... up to `-99` are tried, so runs
    in the same second never share a folder and the folders sort in order. Creating
    the folder is atomic, so two runs can't both get it.
    """
    now = now or datetime.now()
    day_folder: Path = root / now.strftime("%Y%m%d")
    day_folder.mkdir(parents=True, exist_ok=True)

    time_name: str = now.strftime("%H%M%S")
    for n in range(1, MAX_RUNS_PER_SECOND + 1):
        folder: Path = day_folder / (time_name if n == 1 else f"{time_name}-{n:02d}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue

    raise FileExistsError(f"more than {MAX_RUNS_PER_SECOND} runs in {day_folder / time_name}")


class FunctionEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, FunctionType) or callable(o) or isinstance(o, Message.ToolCall):
            return str(o)

        return super().default(o)


async def write_extracted_files(console, files: list[ExtractedTextFile], files_folder_path: Path) -> list[str]:
    """Write each file under `files_folder_path` (W5). Returns the paths that were not written."""
    not_written: list[str] = []
    for text_file in files:
        target: Path | None = safe_child_path(files_folder_path, text_file.path)
        if target is None:
            display_plain(console, f"refused: {text_file.path} (outside files/)")
            not_written.append(text_file.path)
            continue
        try:
            await write_text_file_async(target, text_file.text)
        except OSError as e:
            display_plain(console, f"failed: {text_file.path}: {e}")
            not_written.append(text_file.path)
            continue
        if not text_file.terminated:
            display_plain(console, f"unterminated: {text_file.path}")
    return not_written


async def save_run(console, rsp: RawPromptResponse, root: Path, now: datetime | None = None) -> Path:
    """Write a run's results to a new run folder under `root` (W7), and return the folder.

    Extracted files that can't be written are reported and skipped; the rest are written.
    """

    folder_path: Path = new_run_folder(root, now)
    display_plain(console, f"run saved to {folder_path}")

    try:
        if rsp.thinking:
            await write_text_file_async(folder_path / "thinking.md", rsp.thinking)

        if rsp.content:
            await write_text_file_async(folder_path / "output.md", rsp.content)

        if rsp.message_history:
            message_history_json_str: str = json.dumps(rsp.message_history, cls=FunctionEncoder, indent=4)
            await write_text_file_async(folder_path / "message_history.json", message_history_json_str)

        if rsp.stats:
            # What the request was sent with (K7); unset fields are null.
            stats_file_str: str = json.dumps({**rsp.stats.__dict__, "request": asdict(rsp.settings)}, indent=4)
            await write_text_file_async(folder_path / "stats.json", stats_file_str)

    except Exception as e:
        stack_trace: str = "\n".join(traceback.format_exception(e))
        display_error(console, f"could not write the run to {folder_path}: {e}\n{stack_trace}")
        return folder_path

    embedded_text_files: list[ExtractedTextFile] = extract_embedded_text_files_from_markdown(rsp.content)
    if len(embedded_text_files) == 0:
        return folder_path

    display_text_as_markdown(console, f"{len(embedded_text_files)} embedded text files extracted from response")
    for text_file in embedded_text_files:
        display_text_as_markdown(console, f"- {text_file.path}")

    files_folder_path: Path = folder_path / "files"
    os.makedirs(files_folder_path, exist_ok=True)

    await write_extracted_files(console, embedded_text_files, files_folder_path)
    return folder_path
