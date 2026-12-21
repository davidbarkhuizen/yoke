import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from dacite import DaciteError, from_dict
from dacite.config import Config

CONFIG_FILE_PATH = "./yoke.config.json"


@dataclass
class LogConfig:
    root_folder: str = field(default_factory=lambda: "log")


@dataclass
class FoldersConfig:
    system: str = field(default_factory=lambda: "system")
    user: str = field(default_factory=lambda: "user")


@dataclass
class OllamaConfig:
    host: str = field(default_factory=lambda: "localhost")
    port: int = field(default_factory=lambda: 11434)
    default_model: str = field(default_factory=lambda: "qwen3.6:35b-a3b")


@dataclass
class HarnessConfig:
    max_tool_rounds: int = 10


@dataclass
class YokeConfig:
    ollama: OllamaConfig = field(default_factory=lambda: OllamaConfig())
    folders: FoldersConfig = field(default_factory=lambda: FoldersConfig())
    log: LogConfig = field(default_factory=lambda: LogConfig())
    harness: HarnessConfig = field(default_factory=lambda: HarnessConfig())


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
        return from_dict(data_class=YokeConfig, data=data, config=Config(cast=[Enum]))
    except DaciteError as e:
        raise ConfigError(f"{json_file_path} is invalid: {e}") from e


def write_config_to_json_file(config: YokeConfig, json_file_path: str) -> None:
    with open(json_file_path, "w") as json_file:
        json.dump(asdict(config), json_file)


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
