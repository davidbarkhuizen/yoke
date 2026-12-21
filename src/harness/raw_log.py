"""The raw log of every model request (W8).

Configured once at startup with `config.log.root_folder`. Each request, every tool
round included and failed or cancelled requests too, is appended to
`<root_folder>/YYYYMMDD.log` (the date taken at write time) under a header line
naming the time, the model and the tool round. Until `configure` is called nothing
is written.
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

_root_folder: Path | None = None


def configure(root_folder: str | Path | None) -> None:
    global _root_folder
    _root_folder = Path(root_folder) if root_folder is not None else None


def log_file_path(now: datetime) -> Path | None:
    return _root_folder / f"{now.strftime('%Y%m%d')}.log" if _root_folder is not None else None


def write(model: str, tool_round: int, chat_responses: Sequence[object], failure: BaseException | None = None) -> None:
    now: datetime = datetime.now()
    path: Path | None = log_file_path(now)
    if path is None:
        return

    lines: list[str] = [f"===== {now.isoformat(timespec='seconds')} model={model} tool_round={tool_round} ====="]
    lines.extend(str(chat_response) for chat_response in chat_responses)
    if failure is not None:
        lines.append(f"failed: {type(failure).__name__}: {failure}")

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
