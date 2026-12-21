from pathlib import Path

from ollama import AsyncClient

from common.file_utils import read_binary_file_async, read_text_file_async
from config import YokeConfig
from harness.run_folder import save_run
from harness.tether import prompt_and_handle_tool_calls
from markdown.display import display_error, display_text_as_markdown
from markdown.render import dict_list_to_markdown_table, markdown_file_block_for_text_file
from model.model import RawPromptRequest, RawPromptResponse, TextFile


def context_file_block_for_text_files(console, text_files: list[TextFile]) -> str:

    if len(text_files) == 0:
        return ""

    context_file_block: str = "\n".join(markdown_file_block_for_text_file(f) for f in text_files)

    display_text_as_markdown(console, f"{len(text_files)} text files embedded into context file block:")
    display_text_as_markdown(
        console,
        dict_list_to_markdown_table(
            [{"path": text_file.path, "size (chars)": str(len(text_file.text))} for text_file in text_files]
        ),
    )

    return context_file_block


def structured_user_prompt_from_text_and_files(console, text: str, text_files: list[TextFile]) -> str:

    context_file_block = context_file_block_for_text_files(console, text_files)

    return f"""
# user prompt

## files

{context_file_block}

## text

{text}
"""


async def load_system_prompt_for_task_from_disk(console, tasks_root_folder_path: Path, task: str) -> str | None:

    task_system_prompt_folder_path: Path = tasks_root_folder_path / "task" / task
    task_system_prompt_file_path: Path = task_system_prompt_folder_path / "system.md"

    task_system_prompt_text: str
    try:
        task_system_prompt_text = await read_text_file_async(task_system_prompt_file_path)
    except FileNotFoundError:
        display_error(console, f"unknown task {task}: no system prompt at {task_system_prompt_file_path}")
        return None

    return task_system_prompt_text


def input_file_paths(files_folder: Path) -> list[Path]:
    """Every regular file under `files_folder`, dotfiles included, nothing inside a `.git` folder, sorted (W18)."""
    if not files_folder.is_dir():
        return []
    paths = [
        path
        for path in files_folder.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(files_folder).parts
    ]
    return sorted(paths, key=lambda path: path.relative_to(files_folder).as_posix())


async def load_input_files(console, files_folder: Path) -> list[TextFile]:
    """The text files under `files_folder`, named relative to it. Binary and non-UTF-8 files are skipped and named."""
    text_files: list[TextFile] = []
    for path in input_file_paths(files_folder):
        name: str = path.relative_to(files_folder).as_posix()
        data: bytes = await read_binary_file_async(path)
        if b"\x00" in data:
            console.print(f"skipped: {name} (binary)", markup=False, highlight=False)
            continue
        try:
            text: str = data.decode("utf-8")
        except UnicodeDecodeError:
            console.print(f"skipped: {name} (not valid UTF-8)", markup=False, highlight=False)
            continue
        text_files.append(TextFile(path=name, text=text))
    return text_files


async def load_user_prompt_for_task_from_disk(console, user_prompt_root_folder_path: Path) -> str | None:

    user_prompt_text_file_path: Path = user_prompt_root_folder_path / "specification.md"
    user_prompt_text: str
    try:
        user_prompt_text = await read_text_file_async(user_prompt_text_file_path)
    except FileNotFoundError:
        error: str = f"error: **user prompt text does not exist @  {user_prompt_root_folder_path}**"
        display_text_as_markdown(console, error)
        return None

    user_prompt_files_folder: Path = user_prompt_root_folder_path / "files"
    user_prompt_text_files: list[TextFile] = await load_input_files(console, user_prompt_files_folder)

    return structured_user_prompt_from_text_and_files(console, text=user_prompt_text, text_files=user_prompt_text_files)


async def load_prompt_request_for_task_from_disk(
    console, tasks_root_folder_path: Path, user_prompt_root_folder_path: Path, task: str
) -> RawPromptRequest | None:
    system_prompt: str | None = await load_system_prompt_for_task_from_disk(console, tasks_root_folder_path, task)
    if system_prompt is None:
        return None

    user_prompt: str | None = await load_user_prompt_for_task_from_disk(console, user_prompt_root_folder_path)
    if user_prompt is None:
        return None

    return RawPromptRequest(system_prompt=system_prompt, user_prompts=[user_prompt], tools=[], message_history=[])


async def execute_task(
    config: YokeConfig, client: AsyncClient, console, model: str, task: str, user_specification_name: str
) -> RawPromptResponse | None:

    display_text_as_markdown(
        console,
        dict_list_to_markdown_table(
            [{"task": task, "model": model, "user task specification": user_specification_name}],
            alignment="left",
            column_order=["model", "task", "user task specification"],
        ),
    )

    user_prompt_root_folder_path: Path = Path(config.folders.user) / "task" / user_specification_name
    tasks_system_prompt_root_folder_path: Path = Path(config.folders.system)

    rq: RawPromptRequest | None = await load_prompt_request_for_task_from_disk(
        console, tasks_system_prompt_root_folder_path, user_prompt_root_folder_path, task
    )
    if rq is None:
        return None

    rsp: RawPromptResponse = await prompt_and_handle_tool_calls(
        console, client, model, rq, config.harness.max_tool_rounds
    )

    await save_run(console, rsp, user_prompt_root_folder_path / "generated")
    return rsp
