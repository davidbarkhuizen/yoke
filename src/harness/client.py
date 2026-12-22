"""The Ollama client, with timeouts and TCP keepalive (client-timeout workplan, C1-C8).

The server sends nothing between a request and its first token, which on a CPU
server covers loading the model (about a minute) and evaluating the prompt (minutes
for a long one). So a read timeout can't tell a dead server from a busy one. Instead:

- TCP keepalive with short timings (C1, C2): while the server computes, its kernel
  answers the probes; when its machine is gone, the connection fails after about
  `dead_server_after_s`, as an httpx.ReadError caused by ETIMEDOUT.
- a connect timeout (C3), so a server that doesn't accept connections fails fast
- a long read timeout (C4), as the backstop for a server whose process hangs
- fixed write and pool timeouts (C5)
"""

import socket
from types import ModuleType

import httpx
from ollama import AsyncClient

from config import OllamaConfig

WRITE_TIMEOUT_S: float = 60.0
KEEPALIVE_PROBES: int = 3

SocketOption = tuple[int, int, int]


def keepalive_options(dead_after_s: float | None, sock: ModuleType = socket) -> list[SocketOption]:
    """Socket options that make a connection fail about `dead_after_s` after the peer last answered (C2).

    Only the options `sock` defines are included (C8): all five on Linux; on macOS
    TCP_KEEPALIVE stands in for TCP_KEEPIDLE and there is no user timeout; elsewhere
    perhaps only SO_KEEPALIVE. None turns keepalive off: no options.
    """
    if dead_after_s is None:
        return []

    idle: int = max(1, round(dead_after_s / 2))
    interval: int = max(1, round(dead_after_s / 6))
    options: list[SocketOption] = [(sock.SOL_SOCKET, sock.SO_KEEPALIVE, 1)]

    idle_option: int | None = getattr(sock, "TCP_KEEPIDLE", None)
    if idle_option is None:
        idle_option = getattr(sock, "TCP_KEEPALIVE", None)  # macOS's name for the idle time
    if idle_option is not None:
        options.append((sock.IPPROTO_TCP, idle_option, idle))
    if hasattr(sock, "TCP_KEEPINTVL"):
        options.append((sock.IPPROTO_TCP, sock.TCP_KEEPINTVL, interval))
    if hasattr(sock, "TCP_KEEPCNT"):
        options.append((sock.IPPROTO_TCP, sock.TCP_KEEPCNT, KEEPALIVE_PROBES))
    if hasattr(sock, "TCP_USER_TIMEOUT"):
        options.append((sock.IPPROTO_TCP, sock.TCP_USER_TIMEOUT, round(dead_after_s * 1000)))
    return options


def client_timeout(config: OllamaConfig) -> httpx.Timeout:
    """httpx's four timeouts from the config (C3-C5); a read timeout of None waits for ever."""
    return httpx.Timeout(
        connect=config.connect_timeout_s,
        read=config.read_timeout_s,
        write=WRITE_TIMEOUT_S,
        pool=config.connect_timeout_s,
    )


def client_transport(config: OllamaConfig) -> httpx.AsyncHTTPTransport:
    return httpx.AsyncHTTPTransport(socket_options=keepalive_options(config.dead_server_after_s))


def new_async_ollama_client(config: OllamaConfig) -> AsyncClient:
    """The one place the client is built (C7): every call gets the same timeouts and keepalive."""
    return AsyncClient(
        host=f"http://{config.host}:{config.port}",
        timeout=client_timeout(config),
        transport=client_transport(config),
    )
