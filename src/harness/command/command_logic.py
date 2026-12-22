import asyncio
import errno
import traceback

import httpx
from ollama import ResponseError

from harness.command.abstract import AbstractHarnessCommand
from harness.interrupt import uncancel_current_task
from markdown.display import COMMAND_RULE, display_error, display_plain, display_rule


def caused_by_errno(error: BaseException, number: int) -> bool:
    """Whether `error`, or anything in its chain of causes, is an OSError with errno `number`."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, OSError) and current.errno == number:
            return True
        current = current.__cause__ or current.__context__
    return False


async def execute_harness_command(console, model: str, command: AbstractHarnessCommand, args_text: str) -> bool:
    """Run a command. The one place that turns connection and server errors into a message (finding 17, E1)."""

    server: str = f"{command.config.ollama.host}:{command.config.ollama.port}"

    succeeded: bool = False
    try:
        succeeded = await command.execute(model, args_text)
    except (ConnectionError, httpx.ConnectError, httpx.ConnectTimeout):
        # list(), ps() and non-streaming chat() raise ConnectionError; a streamed chat raises
        # httpx.ConnectError; a connect timeout (client-timeout workplan, C3) is neither.
        display_error(console, f"cannot reach ollama at {server}")
    except httpx.ReadTimeout:
        # The read timeout is the backstop for a server that hangs (C4).
        display_error(
            console,
            f"no response from ollama at {server} for {command.config.ollama.read_timeout_s} s; "
            "for longer prompts, raise ollama.read_timeout_s",
        )
    except httpx.TransportError as e:
        if caused_by_errno(e, errno.ETIMEDOUT):
            # TCP keepalive or the user timeout gave up: the server's machine stopped answering (C1, C6).
            display_error(
                console,
                f"lost connection to ollama at {server}: no answer for {command.config.ollama.dead_server_after_s} s",
            )
        else:
            display_error(console, f"lost connection to ollama at {server}: {type(e).__name__}: {e}")
    except ResponseError as e:
        display_error(console, f"ollama: {e.error} (status {e.status_code})")
    except (KeyboardInterrupt, asyncio.CancelledError):
        uncancel_current_task()
        display_plain(console, "cancelled")
    except Exception as e:
        display_plain(console, "".join(traceback.format_exception(e)))
        display_error(console, f"{command.command} failed: {type(e).__name__}: {e}")

    display_rule(console, COMMAND_RULE)

    return succeeded
