from datetime import datetime, timezone

from ollama import ListResponse, ProcessResponse
from ollama._types import ModelDetails
from rich.table import Table

from conftest import RecordingConsole
from fakes import FakeAsyncClient, listed_model
from harness.command.commands.list_models import ListModelsCommand, list_models_table
from harness.command.commands.ps import PSCommand, ps_table
from harness.command.model_table import format_size

DETAILS = ModelDetails(format="gguf", family="qwen3", parameter_size="8B", quantization_level="Q4_K_M")
DEFAULT = "qwen3.6:35b-a3b_think-code"
LONG = "hf.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:Q4_K_M"


def headings(table: Table) -> list[str]:
    return [str(c.header) for c in table.columns]


def column(table: Table, heading: str) -> list[str]:
    (col,) = [c for c in table.columns if c.header == heading]
    return [str(cell) for cell in col.cells]


def printed(table: Table, width: int = 80) -> str:
    console = RecordingConsole()
    console.width = width
    console.print(table)
    return console.text()


def test_sizes_in_decimal_units() -> None:
    assert format_size(600_000_000) == "600.0 MB"
    assert format_size(4_700_000_000) == "4.7 GB"
    assert format_size(None) == ""


def test_list_models_table() -> None:
    response = ListResponse(
        models=[
            ListResponse.Model(model="b:latest", name="b:latest", size=4_700_000_000, details=DETAILS),
            ListResponse.Model(model="a:1", name="a:1", size=600_000_000, details=DETAILS),
        ]
    )
    table = list_models_table(response)
    assert headings(table) == ["model", "size", "format", "family", "params", "quant"]
    assert column(table, "model") == ["a:1", "b:latest"]
    assert column(table, "size") == ["600.0 MB", "4.7 GB"]
    assert all(c.justify == "right" for c in table.columns)


def test_ps_table_columns_sizes_and_until() -> None:
    expires = datetime(2026, 12, 21, 14, 45, 2, tzinfo=timezone.utc)
    response = ProcessResponse(
        models=[
            ProcessResponse.Model(
                model="a", name="a", size=4_700_000_000, size_vram=600_000_000, context_length=32768,
                expires_at=expires, details=DETAILS,
            )
        ]
    )
    table = ps_table(response)
    assert headings(table) == ["model", "context", "params", "quant", "size", "vram", "until"]
    assert column(table, "size") == ["4.7 GB"]
    assert column(table, "vram") == ["600.0 MB"]
    assert column(table, "context") == ["32768"]
    assert column(table, "until") == [expires.astimezone().strftime("%H:%M:%S")]
    assert all(c.justify == "center" for c in table.columns)


def test_model_without_size_or_details_gives_a_row() -> None:
    table = list_models_table(ListResponse(models=[ListResponse.Model(model="bare")]))
    assert column(table, "model") == ["bare"]
    assert column(table, "size") == [""]
    assert column(table, "quant") == [""]
    ps = ps_table(ProcessResponse(models=[ProcessResponse.Model(model="bare")]))
    assert column(ps, "vram") == [""]
    assert column(ps, "until") == [""]


def test_default_model_row_fits_80_columns_whole() -> None:
    row = ProcessResponse.Model(
        model=DEFAULT, name=DEFAULT, size=22_300_000_000, size_vram=0, context_length=32768,
        expires_at=datetime.now(timezone.utc), details=DETAILS,
    )
    text = printed(ps_table(ProcessResponse(models=[row])))
    assert DEFAULT in text
    assert "…" not in text
    assert max(len(line) for line in text.splitlines()) <= 80


def test_long_names_fold_and_are_never_cut_short() -> None:
    for table in (
        list_models_table(ListResponse(models=[listed_model(LONG), listed_model(DEFAULT)])),
        ps_table(ProcessResponse(models=[ProcessResponse.Model(model=LONG, name=LONG, context_length=4096, details=DETAILS)])),
    ):
        text = printed(table, width=60)
        assert "…" not in text
        assert max(len(line) for line in text.splitlines()) <= 60
        # Names have no spaces, so the first word of each line after the heading rule is
        # the model column's piece on that line; joined, they hold every name whole.
        data_lines = text.splitlines()[2:]
        joined = "".join(line.split()[0] for line in data_lines if line.strip())
        assert LONG in joined


async def test_ps_with_nothing_loaded_says_so(console) -> None:
    assert await PSCommand(None, FakeAsyncClient(), console).execute("m", "") is True  # type: ignore[arg-type]
    assert console.text() == "no models loaded\n"


async def test_list_models_with_no_models_says_so(console) -> None:
    assert await ListModelsCommand(None, FakeAsyncClient(), console).execute("m", "") is True  # type: ignore[arg-type]
    assert console.text() == "no models on the server\n"
