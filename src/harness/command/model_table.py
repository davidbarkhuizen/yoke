from collections.abc import Sequence
from datetime import datetime
from typing import Any

from ollama._types import ModelDetails, SubscriptableBaseModel
from rich import box
from rich.table import Table

MODEL_FIELD: str = "model"


def format_size(size: int | None) -> str:
    """Bytes in decimal units, to one decimal place: GB from 1 GB up, MB below (I2). None shows as empty."""
    if size is None:
        return ""
    if size >= 1_000_000_000:
        return f"{size / 1_000_000_000:.1f} GB"
    return f"{size / 1_000_000:.1f} MB"


def format_time(moment: datetime | None) -> str:
    """A moment as local time, HH:MM:SS; None shows as empty."""
    return moment.astimezone().strftime("%H:%M:%S") if moment is not None else ""


def cell_text(field: str, value: Any, size_fields: Sequence[str]) -> str:
    if field in size_fields:
        return format_size(value)
    if isinstance(value, datetime):
        return format_time(value)
    return "" if value is None else str(value)


def field_value(model: SubscriptableBaseModel, field: str) -> Any:
    """The model's own field, else its `details` field of that name; None if it has neither (E6)."""
    if field in type(model).model_fields:
        return getattr(model, field)
    details: ModelDetails | None = getattr(model, "details", None)
    return getattr(details, field, None) if details is not None else None


def model_table(
    models: Sequence[SubscriptableBaseModel],
    columns: Sequence[tuple[str, str]],
    alignment: str,
    size_fields: Sequence[str] = (),
) -> Table:
    """A table of models from `list()` or `ps()`, one row each, sorted by model (D1).

    `columns` gives (field, heading) pairs, in order; a field is the model's own or
    one of its `details`. Every row has every column, so a model with no `details` or
    no size gets empty cells instead of raising (E6). The model column folds a name
    too long for its width onto further lines instead of cutting it short (N3); the
    other columns never wrap.
    """
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, collapse_padding=True)
    for field, heading in columns:
        if field == MODEL_FIELD:
            table.add_column(heading, justify=alignment, overflow="fold")  # type: ignore[arg-type]
        else:
            table.add_column(heading, justify=alignment, no_wrap=True)  # type: ignore[arg-type]

    for model in sorted(models, key=lambda m: str(getattr(m, MODEL_FIELD, None) or "")):
        table.add_row(*(cell_text(field, field_value(model, field), size_fields) for field, _ in columns))

    return table
