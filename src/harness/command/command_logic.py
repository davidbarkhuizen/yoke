import asyncio
import traceback

import httpx
from ollama import ResponseError

from harness.command.abstract import AbstractHarnessCommand
from harness.interrupt import uncancel_current_task
from markdown.display import display_error, display_text_as_markdown


async def execute_harness_command(console, model: str, command: AbstractHarnessCommand, args_text: str) -> bool:
    """Run a command. The one place that turns connection and server errors into a message (finding 17, E1)."""

    server: str = f"{command.config.ollama.host}:{command.config.ollama.port}"

    succeeded: bool = False
    try:
        succeeded = await command.execute(model, args_text)
    except (ConnectionError, httpx.ConnectError):
        # list(), ps() and non-streaming chat() raise ConnectionError; a streamed chat raises httpx.ConnectError
        print()
        display_error(console, f"cannot reach ollama at {server}")
    except httpx.TransportError as e:
        print()
        display_error(console, f"lost connection to ollama at {server}: {type(e).__name__}: {e}")
    except ResponseError as e:
        print()
        display_error(console, f"ollama: {e.error} (status {e.status_code})")
    except (KeyboardInterrupt, asyncio.CancelledError):
        uncancel_current_task()
        console.print("cancelled", markup=False, highlight=False)
    except Exception as e:
        stack_trace: str = "\n".join(traceback.format_exception(e))
        error_message: str = f"error: unhandled exception during harness command execution - {e} - {stack_trace}"
        display_text_as_markdown(console, error_message)

    display_text_as_markdown(console, "=" * 80)

    return succeeded
