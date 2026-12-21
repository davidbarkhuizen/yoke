import io
from pathlib import Path

import pytest
from rich.console import Console

from fakes import FakeAsyncClient


class RecordingConsole(Console):
    """A console that writes to memory; `text()` gives what was printed."""

    def __init__(self) -> None:
        super().__init__(file=io.StringIO(), width=200, force_terminal=False, color_system=None)

    def text(self) -> str:
        file = self.file
        assert isinstance(file, io.StringIO)
        return file.getvalue()


@pytest.fixture
def console() -> RecordingConsole:
    return RecordingConsole()


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run the test inside an empty temporary directory."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client() -> FakeAsyncClient:
    return FakeAsyncClient()


@pytest.fixture(autouse=True)
def raw_log_off():
    """The raw log is module state: off unless a test configures it, and off again afterwards."""
    from harness import raw_log

    raw_log.configure(None)
    yield
    raw_log.configure(None)


@pytest.fixture(autouse=True)
def model_check_reset():
    """What model_check has read and shown is module state: cleared around every test."""
    from harness import model_check

    model_check.reset()
    yield
    model_check.reset()
