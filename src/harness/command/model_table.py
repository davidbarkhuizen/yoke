from collections.abc import Sequence
from typing import Any

from ollama._types import ModelDetails, SubscriptableBaseModel

from markdown.render import dict_list_to_markdown_table


def format_size(size: int | None) -> str:
    """Bytes in decimal units, to one decimal place: GB from 1 GB up, MB below (I2). None shows as empty."""
    if size is None:
        return ""
    if size >= 1_000_000_000:
        return f"{size / 1_000_000_000:.1f} GB"
    return f"{size / 1_000_000:.1f} MB"


def model_table(
    models: Sequence[SubscriptableBaseModel],
    exclude: Sequence[str],
    key_map: dict[str, str],
    alignment: str,
    size_fields: Sequence[str],
    column_order: list[str] | None = None,
) -> str:
    """A markdown table of models from `list()` or `ps()`, one row each, sorted by model (D1).

    The model's own fields and its `details` fields become columns, minus `exclude`,
    renamed by `key_map`. Every row has every column, so a model with no `details` or
    no size gets empty cells instead of raising (E6).
    """
    rows: list[dict[str, Any]] = []
    for model in models:
        values: dict[str, Any] = {k: getattr(model, k) for k in type(model).model_fields if k != "details"}
        details: ModelDetails | None = getattr(model, "details", None)
        values.update({k: getattr(details, k) if details is not None else None for k in ModelDetails.model_fields})

        row: dict[str, Any] = {}
        for key, value in values.items():
            if key in exclude:
                continue
            row[key_map.get(key, key)] = format_size(value) if key in size_fields else value
        rows.append(row)

    rows.sort(key=lambda row: str(row.get("model") or ""))
    return dict_list_to_markdown_table(rows, alignment, column_order=column_order)
