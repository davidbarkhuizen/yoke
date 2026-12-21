from ollama import ListResponse, ProcessResponse
from ollama._types import ModelDetails

from harness.command.commands.list_models import list_models_table
from harness.command.commands.ps import ps_table
from harness.command.model_table import format_size


def rows(table: str) -> list[list[str]]:
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines()]


def column(table: str, name: str) -> list[str]:
    header, _, *data = rows(table)
    i = header.index(name)
    return [r[i] for r in data]


DETAILS = ModelDetails(format="gguf", family="qwen3", parameter_size="8B", quantization_level="Q4_K_M")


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
    header = rows(table)[0]
    assert header[0] == "model"
    assert set(header) == {"model", "name", "size", "format", "family", "params", "quant"}
    assert column(table, "model") == ["a:1", "b:latest"]
    assert column(table, "size") == ["600.0 MB", "4.7 GB"]
    assert rows(table)[1][0] == "---:"


def test_ps_table_converts_size_vram() -> None:
    response = ProcessResponse(
        models=[ProcessResponse.Model(model="a", name="a", size=4_700_000_000, size_vram=600_000_000, details=DETAILS)]
    )
    table = ps_table(response)
    header = rows(table)[0]
    assert set(header) == {"model", "name", "size", "size_vram", "context_length", "parameter_size", "quantization_level"}
    assert column(table, "size") == ["4.7 GB"]
    assert column(table, "size_vram") == ["600.0 MB"]
    assert rows(table)[1][0] == ":---:"


def test_model_without_size_or_details_gives_a_row() -> None:
    table = list_models_table(ListResponse(models=[ListResponse.Model(model="bare")]))
    assert column(table, "model") == ["bare"]
    assert column(table, "size") == [""]
    assert column(table, "quant") == [""]
    ps = ps_table(ProcessResponse(models=[ProcessResponse.Model(model="bare")]))
    assert column(ps, "size_vram") == [""]
