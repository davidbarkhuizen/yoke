import json
from dataclasses import asdict, dataclass, field
from typing import Any

from dacite import DaciteError, from_dict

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


@dataclass
class HarnessConfig:
    max_tool_rounds: int = 10


@dataclass
class YokeConfig:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    folders: FoldersConfig = field(default_factory=FoldersConfig)
    log: LogConfig = field(default_factory=LogConfig)
    harness: HarnessConfig = field(default_factory=HarnessConfig)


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
        return from_dict(data_class=YokeConfig, data=data)
    except DaciteError as e:
        raise ConfigError(f"{json_file_path} is invalid: {e}") from e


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
