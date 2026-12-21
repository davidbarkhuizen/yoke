import argparse
import asyncio
import readline  # noqa: F401  do not remove: gives input() line editing and history
import sys
import traceback

from config import CONFIG_FILE_PATH, ConfigError, YokeConfig, configure_from_json_file
from harness.yoke import yoke


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="yoke", description="yoke: a command-line harness for Ollama models")
    parser.add_argument(
        "--config",
        metavar="PATH",
        help=f"the config file to use (default: {CONFIG_FILE_PATH}, created with the defaults if missing)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)

    try:
        config: YokeConfig = configure_from_json_file(arguments.config)
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2

    try:
        asyncio.run(yoke(config))
    except KeyboardInterrupt:
        return 130
    except Exception:
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
