import json
import sys
from dataclasses import asdict, dataclass, field
from typing import Any

from dacite import DaciteError, from_dict

from request_settings import DEFAULT_ENTRY, RequestSettings, SettingsError, check_request_settings, settings_for_model

CONFIG_FILE_PATH = "./yoke.config.json"


# The one source of defaults (W12). The shipped yoke.config.json equals asdict(YokeConfig()),
# and a test keeps it that way.


@dataclass
class LogConfig:
    root_folder: str = "log"


@dataclass
class FoldersConfig:
    system: str = "system"
    user: str = "user"


@dataclass
class OllamaConfig:
    host: str = "localhost"
    port: int = 11434
    default_model: str = "qwen3.6:35b-a3b_think-code"
    # How long to wait (client-timeout workplan): for a connection (C3); for any bytes from the
    # server, null = for ever (C4); and until a server that stopped answering keepalive probes
    # counts as gone, null = keepalive off (C1, C2).
    connect_timeout_s: int | float = 10
    read_timeout_s: int | float | None = 3600
    dead_server_after_s: int | float | None = 60


@dataclass
class HarnessConfig:
    max_tool_rounds: int = 10
    # A status line while waiting for a reply's first chunk, on a terminal only (waiting-indicator A3).
    show_waiting: bool = True


@dataclass
class YokeConfig:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    folders: FoldersConfig = field(default_factory=FoldersConfig)
    log: LogConfig = field(default_factory=LogConfig)
    harness: HarnessConfig = field(default_factory=HarnessConfig)
    # Request settings per model, with "*" for every model (request-settings workplan, K1).
    # Unset fields are not sent, so the model's Modelfile applies (K3).
    models: dict[str, RequestSettings] = field(default_factory=lambda: {DEFAULT_ENTRY: RequestSettings()})


def settings_for(config: YokeConfig, model: str) -> RequestSettings:
    """The request settings for `model`: the "*" entry with the model's own entry over it."""
    return settings_for_model(config.models, model)


class ConfigError(Exception):
    """The config file can't be used; the message says why, in one line."""


def load_config_from_json_file(json_file_path: str) -> YokeConfig:
    """Load a config file. Raises FileNotFoundError if it's missing and ConfigError if it's invalid."""

    try:
        with open(json_file_path) as f:
            data: Any = json.load(f)
    except json.JSONDecodeError as e:
        raise ConfigError(f"{json_file_path} is invalid: {e}") from e

    if not isinstance(data, dict):
        raise ConfigError(f"{json_file_path} is invalid: it must hold a JSON object")

    try:
        config: YokeConfig = from_dict(data_class=YokeConfig, data=data)
    except DaciteError as e:
        raise ConfigError(f"{json_file_path} is invalid: {e}") from e

    for name in ("connect_timeout_s", "read_timeout_s", "dead_server_after_s"):
        value = getattr(config.ollama, name)
        if value is not None and (isinstance(value, bool) or value <= 0):
            raise ConfigError(f"{json_file_path} is invalid: ollama.{name} must be a positive number, not {value!r}")

    warnings: list[str] = []
    for name, settings in config.models.items():
        try:
            warnings.extend(check_request_settings(settings, f"models[{name!r}]"))
        except SettingsError as e:
            raise ConfigError(f"{json_file_path} is invalid: {e}") from e
    for warning in warnings:
        print(f"warning: {json_file_path}: {warning}", file=sys.stderr)

    return config


def write_config_to_json_file(config: YokeConfig, json_file_path: str) -> None:
    with open(json_file_path, "w") as json_file:
        json.dump(asdict(config), json_file, indent=2)
        json_file.write("\n")


def create_new_default_config(json_config_file_path: str) -> YokeConfig:
    config = YokeConfig()
    write_config_to_json_file(config=config, json_file_path=json_config_file_path)
    print(f"new config created at {json_config_file_path}")
    return config


def configure_from_json_file(json_config_file_path: str | None = None) -> YokeConfig:
    """The config from the named file, or from ./yoke.config.json when none is named (W17).

    A missing default file is created with the defaults; a missing named file is an
    error. Raises ConfigError if the file can't be used.
    """

    if json_config_file_path is not None:
        try:
            return load_config_from_json_file(json_config_file_path)
        except FileNotFoundError as e:
            raise ConfigError(f"{json_config_file_path} does not exist") from e

    try:
        return load_config_from_json_file(CONFIG_FILE_PATH)
    except FileNotFoundError:
        return create_new_default_config(CONFIG_FILE_PATH)
