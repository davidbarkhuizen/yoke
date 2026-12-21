import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def bash(command: str, cwd: Path = REPO) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "--norc", "--noprofile", "-c", command], cwd=cwd, capture_output=True, text=True)


def test_help_names_the_real_commands() -> None:
    result = bash("./yoke help")
    assert result.returncode == 0
    assert "./yoke [ arp-scan | clean | help | install | test ]" in result.stdout


def test_launcher_functions_do_not_leak_into_the_shell() -> None:
    result = bash("./yoke help > /dev/null; type -t test; type -t yoke_usage || echo none")
    assert result.stdout.split() == ["builtin", "none"]


def test_clean_removes_caches_without_sudo(tmp_path: Path) -> None:
    shutil.copy(REPO / "yoke", tmp_path / "yoke")
    for folder in ["src/a/__pycache__", "tests/__pycache__", ".pytest_cache", ".venv/lib/__pycache__"]:
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "x").write_text("x")
    (tmp_path / "src/a/keep.py").write_text("x")

    assert bash("./yoke clean", cwd=tmp_path).returncode == 0
    left = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert left == [".venv/lib/__pycache__/x", "src/a/keep.py", "yoke"]
    assert "sudo" not in (REPO / "yoke").read_text().split("yoke_clean ()")[1].split("}")[0]
