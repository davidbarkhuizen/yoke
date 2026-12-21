import os
from pathlib import Path

import pytest

from common.file_utils import safe_child_path
from config import FoldersConfig, YokeConfig
from fakes import FakeAsyncClient, reply
from harness.run_folder import write_extracted_files
from harness.task.task_logic import execute_task, load_input_files
from model.model import ExtractedTextFile


def files_written(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "path", ["../x", "../../etc/x", "a/../../x", "/tmp/evil", "a\x00b", ".", "./", "a/..", ""]
)
def test_unsafe_paths_are_refused(tmp_path: Path, path: str) -> None:
    root = tmp_path / "files"
    root.mkdir()
    assert safe_child_path(root, path) is None


def test_symlink_out_of_the_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "files"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside)
    assert safe_child_path(root, "link/x") is None


async def test_refused_paths_write_nothing_outside(tmp_path: Path, console) -> None:
    root = tmp_path / "run" / "files"
    root.mkdir(parents=True)
    bad = ["../x", "../../etc/x", "a/../../x", str(tmp_path / "evil"), ".", "./", "a/.."]
    files = [ExtractedTextFile(path=p, text="bad") for p in bad] + [ExtractedTextFile("a/b/c.py", "good")]
    not_written = await write_extracted_files(console, files, root)
    assert not_written == bad
    assert files_written(tmp_path) == {"run/files/a/b/c.py"}
    assert (root / "a/b/c.py").read_text() == "good"
    assert console.text().count("refused: ") == len(bad)


async def test_one_failed_write_does_not_stop_the_rest(tmp_path: Path, console) -> None:
    root = tmp_path / "files"
    root.mkdir()
    files = [ExtractedTextFile("a", "file"), ExtractedTextFile("a/b", "under a file"), ExtractedTextFile("c", "c")]
    assert await write_extracted_files(console, files, root) == ["a/b"]
    assert files_written(root) == {"a", "c"}
    assert "failed: a/b" in console.text()


async def test_unterminated_file_is_written_and_reported(tmp_path: Path, console) -> None:
    files = [ExtractedTextFile("a.py", "x", terminated=False)]
    assert await write_extracted_files(console, files, tmp_path) == []
    assert (tmp_path / "a.py").read_text() == "x"
    assert "unterminated: a.py" in console.text()


def make_files(root: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


async def test_input_files(tmp_path: Path, console) -> None:
    make_files(
        tmp_path,
        {
            "Makefile": b"all:\n",
            "LICENSE": b"MIT\n",
            ".gitignore": b"*.pyc\n",
            "dir/Dockerfile": b"FROM x\r\n",
            "b.py": b"print(1)\n",
            ".git/config": b"[core]\n",
            "sub/.git/HEAD": b"ref\n",
            "image.bin": b"\x89PNG\x00\x01",
            "latin1.txt": "café".encode("latin-1"),
        },
    )
    files = await load_input_files(console, tmp_path)
    assert [f.path for f in files] == [".gitignore", "LICENSE", "Makefile", "b.py", "dir/Dockerfile"]
    assert files[-1].text == "FROM x\r\n"
    out = console.text()
    assert "skipped: image.bin (binary)" in out
    assert "skipped: latin1.txt (not valid UTF-8)" in out


async def test_pycache_folders_are_skipped_silently(tmp_path: Path, console) -> None:
    make_files(
        tmp_path,
        {
            "__pycache__/a.cpython-314.pyc": b"\x00\x01pyc",
            "pkg/__pycache__/b.cpython-314.pyc": b"\x00\x02pyc",
            "pkg/__pycache__/notes.txt": b"text, but inside a cache folder\n",
            "__pycache__.txt": b"a file, not the folder\n",
            "my__pycache__/x.py": b"x = 1\n",
            ".git/HEAD": b"ref\n",
            "photo.png": b"\x89PNG\x00",
        },
    )
    files = await load_input_files(console, tmp_path)
    assert [f.path for f in files] == ["__pycache__.txt", "my__pycache__/x.py"]
    out = console.text()
    assert "__pycache__/" not in out and ".git" not in out
    assert out == "skipped: photo.png (binary)\n"


async def test_missing_files_folder_gives_no_files(tmp_path: Path, console) -> None:
    assert await load_input_files(console, tmp_path / "nope") == []


OLD_STYLE_OUTPUT = """**`README.md`**
```markdown
# title

```python
x = 1
```

end of readme
```

**`main.py`**
```python
print(1)
```
"""


async def test_task_run_extracts_a_markdown_file_with_a_code_block_whole(workdir: Path, console) -> None:
    make_files(
        workdir,
        {
            "system/task/write-code/system.md": b"write code",
            "user/task/demo/specification.md": b"make a readme",
            "user/task/demo/files/Makefile": b"all:\n",
        },
    )
    config = YokeConfig(folders=FoldersConfig(system="system", user="user"))
    client = FakeAsyncClient(streams=[reply("m", content=OLD_STYLE_OUTPUT)])

    rsp = await execute_task(config, client, console, "m", "write-code", "demo")  # type: ignore[arg-type]
    assert rsp is not None and not rsp.failed

    (run,) = [p for p in (workdir / "user/task/demo/generated").rglob("files") if p.is_dir()]
    assert (run / "README.md").read_text() == "# title\n\n```python\nx = 1\n```\n\nend of readme"
    assert (run / "main.py").read_text() == "print(1)"

    user_prompt = client.chat_requests()[0].messages[-1]["content"]
    assert "**`Makefile`**" in user_prompt
    assert os.sep + "files" + os.sep not in user_prompt
