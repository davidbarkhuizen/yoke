"""Client-timeout probes (client-timeout workplan, "Probed locally"): run against a local silent server.

Usage: .venv/bin/python tools/probe_client_timeouts.py

- whether the transport's keepalive options reach the live socket (read back mid-stream)
- what list() and a stalled streamed chat() raise when the read timeout runs out
- whether httpx.ConnectTimeout is an httpx.ConnectError (it isn't)
"""

import asyncio
import socket
import sys
import time
from pathlib import Path

import httpx
from ollama import AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from harness.client import keepalive_options  # noqa: E402

LINE = b'{"model":"m","message":{"role":"assistant","content":"hi"},"done":false}\n'
STALL = b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\nTransfer-Encoding: chunked\r\n\r\n"
STALL += b"%x\r\n%s\r\n" % (len(LINE), LINE)


async def main() -> None:
    mode = {"stall": False}

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        if mode["stall"]:
            writer.write(STALL)
            await writer.drain()
        await asyncio.sleep(30)

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    options = keepalive_options(60)

    mode["stall"] = True
    async with httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(socket_options=options), timeout=2) as http:
        async with http.stream("POST", f"http://127.0.0.1:{port}/api/chat", content=b"{}") as response:
            sock = response.extensions["network_stream"].get_extra_info("socket")
            print("options set:", options)
            print("read back:", [sock.getsockopt(level, name) for level, name, _ in options])

    client = AsyncClient(
        host=f"http://127.0.0.1:{port}",
        timeout=httpx.Timeout(10, read=1.0),
        transport=httpx.AsyncHTTPTransport(socket_options=options),
    )
    mode["stall"] = False
    t = time.time()
    try:
        await client.list()
    except Exception as e:
        print(f"list() on a silent server: {type(e).__module__}.{type(e).__name__} after {time.time() - t:.1f} s")

    mode["stall"] = True
    t = time.time()
    try:
        async for part in await client.chat(model="m", messages=[{"role": "user", "content": "x"}], stream=True):
            print("chunk:", part.message.content)
    except Exception as e:
        print(f"stalled stream: {type(e).__module__}.{type(e).__name__} after {time.time() - t:.1f} s")

    print("ConnectTimeout is a ConnectError:", issubclass(httpx.ConnectTimeout, httpx.ConnectError))
    print("kernel tcp_keepalive_time:", Path("/proc/sys/net/ipv4/tcp_keepalive_time").read_text().strip()
          if Path("/proc/sys/net/ipv4/tcp_keepalive_time").exists() else "n/a")
    server.close()


asyncio.run(main())
