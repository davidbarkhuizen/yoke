"""Request settings sent with each chat request: `num_ctx`, `think` and other Ollama options.

See docs/request-settings-workplan.md. A field that is unset is not sent, so the
server's default applies: the model's Modelfile, else Ollama's own (K3). Settings come
from the config's `models` section (a `"*"` entry and per-model entries, K1) and,
for a task, from `system/task/<task>/settings.json` (K10), merged field by field.
"""

import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from dacite import DaciteError, from_dict
from ollama import Options

DEFAULT_ENTRY: str = "*"
THINK_LEVELS: tuple[str, ...] = ("low", "medium", "high")
TASK_SETTINGS_FILE: str = "settings.json"

# Options the server accepts that the pinned client's Options model lacks (R0; ollama-python #829 adds them).
SERVER_OPTIONS_MISSING_FROM_CLIENT: frozenset[str] = frozenset({"min_p", "draft_num_predict"})
KNOWN_OPTIONS: frozenset[str] = frozenset(Options.model_fields) | SERVER_OPTIONS_MISSING_FROM_CLIENT


class SettingsError(ValueError):
    """Settings that can't be used; the message says why, in one line."""


@dataclass
class RequestSettings:
    num_ctx: int | None = None
    think: bool | str | None = None
    options: dict[str, Any] = field(default_factory=dict)

    def merged_over(self, base: "RequestSettings") -> "RequestSettings":
        """These settings over `base`, field by field; for `options`, key by key. Unset fields keep `base`'s."""
        return RequestSettings(
            num_ctx=self.num_ctx if self.num_ctx is not None else base.num_ctx,
            think=self.think if self.think is not None else base.think,
            options={**base.options, **self.options},
        )

    def chat_options(self) -> dict[str, Any] | None:
        """The `options` to send: the pass-through options plus `num_ctx`; None if there are none."""
        options: dict[str, Any] = dict(self.options)
        if self.num_ctx is not None:
            options["num_ctx"] = self.num_ctx
        return options or None

    def is_empty(self) -> bool:
        return self.num_ctx is None and self.think is None and not self.options


TYPED_FIELDS: frozenset[str] = frozenset(f.name for f in fields(RequestSettings) if f.name != "options")


def check_request_settings(settings: RequestSettings, where: str) -> list[str]:
    """Raise SettingsError for settings that can't be sent; return warnings for unknown option names (K2, K5)."""
    num_ctx = settings.num_ctx
    if num_ctx is not None and (isinstance(num_ctx, bool) or not isinstance(num_ctx, int) or num_ctx <= 0):
        raise SettingsError(f"{where}: num_ctx must be a positive integer, not {num_ctx!r}")

    think = settings.think
    if think is not None and not isinstance(think, bool) and think not in THINK_LEVELS:
        raise SettingsError(f"{where}: think must be true, false or one of {', '.join(THINK_LEVELS)}, not {think!r}")

    duplicated = sorted(TYPED_FIELDS & set(settings.options))
    if duplicated:
        raise SettingsError(f"{where}: set {', '.join(duplicated)} as its own field, not inside options")

    return [
        f"{where}: unknown option {name}; the server will ignore it if it doesn't know it either"
        for name in sorted(set(settings.options) - KNOWN_OPTIONS)
    ]


def request_settings_from_dict(data: Any, where: str) -> tuple[RequestSettings, list[str]]:
    """Parse and check one settings entry. Raises SettingsError; returns the settings and any warnings."""
    if not isinstance(data, dict):
        raise SettingsError(f"{where}: must be a JSON object")
    try:
        settings = from_dict(data_class=RequestSettings, data=data)
    except DaciteError as e:
        raise SettingsError(f"{where}: {e}") from e
    return settings, check_request_settings(settings, where)


def settings_for_model(models: dict[str, RequestSettings], model: str) -> RequestSettings:
    """The `"*"` entry, with the model's own entry over it (K1). `foo` also finds `foo:latest`'s entry, and back."""
    base: RequestSettings = models.get(DEFAULT_ENTRY, RequestSettings())

    candidates: list[str] = [model]
    if ":" not in model:
        candidates.append(f"{model}:latest")
    elif model.endswith(":latest"):
        candidates.append(model.removesuffix(":latest"))

    for name in candidates:
        if name in models:
            return models[name].merged_over(base)
    return base


def load_task_settings(system_root: Path, task: str) -> tuple[RequestSettings | None, list[str]]:
    """A task's own settings from `system/task/<task>/settings.json` (K10), or None if it has none.

    Raises SettingsError if the file is there but can't be used.
    """
    path: Path = system_root / "task" / task / TASK_SETTINGS_FILE
    try:
        text: str = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, []
    except OSError as e:
        raise SettingsError(f"{path}: {e}") from e

    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError as e:
        raise SettingsError(f"{path} is invalid: {e}") from e

    return request_settings_from_dict(data, str(path))
