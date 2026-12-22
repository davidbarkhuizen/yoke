# Workplan: notice when the Ollama server stops answering

**Owner's answer, 2026-12-22: build it; P1 no (V2 skips the iptables step).**

**Status: finished 2026-12-22.** V1 #32, V2 #33 (the live check below).

During the small-fixes live check (U4, 2026-12-21), jebel lost power while the first
query was waiting for its model to load. The harness then waited for 15 minutes with
no message, until the test driver gave up. Ctrl-C would have cancelled it, but
nothing told the user anything was wrong. This plan makes a server that stops
answering show up as one error line, without cutting short the long silent waits
that are normal here.

Decisions are numbered **C1–C8**, stages **V0–V2** and open questions **P1**, so
they don't clash with the earlier plans' W, S, O, K, R, Q, N and U numbers.

## What was checked while writing this plan

### The client

- `new_async_ollama_client` (`src/harness/tether.py`) builds
  `AsyncClient(host=...)` with nothing else. The `ollama` 0.6.5 client's default is
  `timeout=None`, so no httpx timeout applies at all.
- `AsyncClient(host, timeout=..., **kwargs)` passes `timeout` and every other
  keyword (such as `transport=`) straight to `httpx.AsyncClient`.
- The client turns only `httpx.ConnectError` into the built-in `ConnectionError`,
  and only for non-streaming calls. `httpx.ConnectTimeout` is **not** a subclass of
  `ConnectError`; it would reach the one handler as a generic `TransportError` and
  be reported as "lost connection" instead of "cannot reach".
- **Kernel defaults on this machine:** TCP keepalive is off on a new socket
  (`SO_KEEPALIVE` 0); if it is turned on, the first probe waits
  `tcp_keepalive_time` = 7200 s. `tcp_retries2` = 15, so unacknowledged data is
  retried for about 15 minutes.

  So a peer that vanishes without a reset, as a power cut does, leaves a
  connection that is only waiting to read open for good. That is what U4 saw.

### Probed locally (`httpx` 0.29.0, `ollama` 0.6.5, Linux, 2026-12-22)

Against a local server that never answers:

| Probe | Result |
| --- | --- |
| `httpx.AsyncHTTPTransport(socket_options=[...])` passed as `transport=` to `ollama.AsyncClient`; the options read back from the live socket mid-stream | `SO_KEEPALIVE` 1, `TCP_KEEPIDLE` 30, `TCP_KEEPINTVL` 10, `TCP_KEEPCNT` 3, `TCP_USER_TIMEOUT` 60000 ms: **all applied** |
| `list()` against a server that accepts and never answers, read timeout 1 s | `httpx.ReadTimeout` after 1.0 s |
| a streamed `chat()` that sends one chunk and then goes silent, read timeout 1 s | the chunk arrives, then `httpx.ReadTimeout` after 1.0 s |

### How long the server is silent when it's working (jebel)

The server sends nothing between the request and the first token. That gap covers
loading the model and evaluating the whole prompt:
- **Model load:** about 60–70 s.
- **Cold prompt evaluation:** about 50–74 tokens/s. The 21,642-token
  `summarise-code` prompt took 437 s; a full 32k prompt takes about 8–11 minutes.
- **Larger contexts:** 128k would take about 30–45 minutes, and the model's maximum
  (262144) more than an hour.

After the first token, chunks arrive every fraction of a second, thinking included.

So **a read timeout alone can't tell a dead server from a busy one.** It would have
to be longer than the longest prompt evaluation, which is the very wait that U4's
problem made unbearable.

## Decisions

Each is settled here, with the alternatives weighed. Any can be reopened before its
stage starts.

### C1. A dead server is detected by TCP keepalive, not by a read timeout

- **Chosen:** the client's transport turns on TCP keepalive with short timings, and
  sets `TCP_USER_TIMEOUT`.
  - While the server is computing, its kernel answers the keepalive probes, so a
    long load or prompt evaluation is never cut short, however long it takes.
  - When the server's machine is gone (power cut, network down, crash), the probes
    go unanswered. The socket fails with `ETIMEDOUT`, which reaches the harness as
    `httpx.ReadError`.
  - `TCP_USER_TIMEOUT` bounds the other case: request bytes the server never
    acknowledged.
  - Pros: detection is independent of how slow the model is; no extra requests; no
    harness code runs while waiting; the probes are a few bytes every 10 s.
  - Cons: it doesn't catch a server whose machine is up but whose Ollama process has
    hung with its connection open (C4 covers that); the socket options are
    platform-specific (C8); it can't be shown working without dropping packets
    (V2, P1).
- Alternative: **a read timeout only.**
  - Pros: portable; one setting.
  - Cons: it must exceed the longest prompt evaluation (more than an hour at large
    contexts), so a dead server goes unnoticed for that long; a shorter one kills
    long runs that would have succeeded, and loses their compute.
- Alternative: **a heartbeat from the harness.** While waiting for the first token,
  call `ps()` every 30 s on a second connection, and fail the request if that can't
  connect.
  - Pros: portable; it also notices a machine that's up but has lost its network.
  - Cons: more code, running concurrently with the request and cancelled with it;
    requests to the server during a load; it notices only failures to connect, not a
    hung process (a hung server can still accept connections).

### C2. Keepalive timings: a dead server shows up within about a minute

- **Chosen:** a config field, `ollama.dead_server_after_s`, default 60. The socket
  options are derived from it:
  - `TCP_KEEPIDLE` = 30 s, a half
  - `TCP_KEEPINTVL` = 10 s, a sixth
  - `TCP_KEEPCNT` = 3
  - `TCP_USER_TIMEOUT` = 60 s

  The connection then fails about 60 s after the server last answered. `null` turns
  keepalive off (as today).
  - Pros: one number with a plain meaning; a minute fits a LAN, where answers take
    milliseconds.
  - Cons: on a link that drops for a minute (wifi roaming), a request that would have
    recovered fails; raise the number there.
- Alternative: **fixed constants, no config.**
  - Pros: nothing to document.
  - Cons: a remote server over a poor link would need a code change.
- Alternative: **expose all four socket options.**
  - Pros: full control.
  - Cons: four numbers whose interplay few people know.

### C3. Connecting has a 10-second timeout

- **Chosen:** `ollama.connect_timeout_s`, default 10, gives an httpx connect timeout.
  A server that doesn't answer the connection attempt then gets one
  `cannot reach ollama` line within 10 s. The one handler (C6) treats
  `httpx.ConnectTimeout` like `httpx.ConnectError`.
  - Pros: a host that is off, or a wrong address, fails fast; on a LAN, a working
    connection takes milliseconds.
  - Cons: none that matter; it's configurable for slow links.
- Alternative: **leave connect timeouts to the kernel.**
  - Pros: nothing to do.
  - Cons: SYN retries take about 2 minutes on Linux when nothing answers.

### C4. A long read timeout stays as a backstop for a hung server

- **Chosen:** `ollama.read_timeout_s`, default 3600, the longest wait for any bytes
  from the server; `null` means none.
  - An hour covers cold prompt evaluation of about 200k tokens at jebel's speed, so
    no realistic run with the default model (32k) comes near it.
  - It only matters when the server's machine answers keepalive but Ollama sends
    nothing: a hung process.
  - The error line says how to raise it (C6).
  - httpx applies it per read, so it bounds the gap between chunks, not the whole
    reply; a reply that streams for hours is fine.
  - Pros: a hung server ends eventually; long legitimate runs aren't cut short.
  - Cons: an hour is a long time to notice a hung server (Ctrl-C works meanwhile);
    a user who raises `num_ctx` near the maximum must raise this too, which the
    README says.
- Alternative: **no read timeout.**
  - Pros: never cuts anything short.
  - Cons: a hung server is a silent wait forever, the same symptom as U4.
- Alternative: **scale it from `num_ctx`** (for example, the context at 20 tokens/s,
  plus the load time).
  - Pros: right for every context size.
  - Cons: the speed depends on the machine and the model, which the harness doesn't
    know. It could come later, built on the request settings, if the fixed backstop
    proves wrong.

### C5. Write and pool timeouts

- **Chosen:** a write timeout of 60 s (requests are small, so a write that stalls
  that long means the connection is gone); the pool timeout equals the connect
  timeout. Both are fixed, not configured.
  - Pros: complete coverage of httpx's four timeouts; nothing more for the user to
    set.
  - Cons: none.

### C6. Each failure is one line through the one handler

- **Chosen:** `execute_harness_command` (`command_logic.py`) gives:
  - `httpx.ConnectTimeout` (with `ConnectError` and `ConnectionError`):
    `cannot reach ollama at HOST:PORT`
  - `httpx.ReadTimeout`:
    `no response from ollama at HOST:PORT for 3600 s; for longer prompts, raise ollama.read_timeout_s`
  - a `TransportError` whose cause is `ETIMEDOUT` (the keepalive or user timeout of
    C1):
    `lost connection to ollama at HOST:PORT: no answer for 60 s`
  - any other `TransportError`: unchanged,
    `lost connection to ollama at HOST:PORT: <type>: <message>`

  The streamed text so far stays on screen, and U2's `end_line()` puts the error on
  its own line. The raw log records the failure (as now), and no run folder is
  written for a failed request (as now).
  - Pros: each line says what happened and what to do; one place, as the
    code-review plan's E1 set up.
  - Cons: the `ETIMEDOUT` check walks the exception's `__cause__` and
    `__context__` chain, since httpx wraps the `OSError`.
- Alternative: **leave the messages as they are.**
  - Pros: no handler change.
  - Cons: a connect timeout would say "lost connection", which is wrong; a read
    timeout wouldn't say which setting to change.

### C7. One place builds the client from the config

- **Chosen:**
  - `new_async_ollama_client(config.ollama)` builds the `httpx.Timeout` (C3–C5) and
    an `httpx.AsyncHTTPTransport(socket_options=keepalive_options(...))` (C1, C2),
    and passes both to `AsyncClient`.
  - `keepalive_options(dead_after_s, sock=socket)` returns the option list; it takes
    the `socket` module as a parameter so tests can pass one that lacks some
    constants.
  - The three new fields go on `OllamaConfig`; the shipped `yoke.config.json` gains
    them (the equality test keeps the two in step); the load-time checks require
    positive numbers or `null`, exit code 2 otherwise.
  - Pros: one place to read and test; every call (`chat`, `list`, `ps`, `show`)
    gets the same protection.
  - Cons: none.

### C8. Where the platform lacks an option, the rest still apply

- **Chosen:** `keepalive_options` includes only the options the `socket` module
  defines:
  - **Linux:** all five.
  - **macOS:** `SO_KEEPALIVE`, `TCP_KEEPALIVE` (its name for the idle time; used
    when `TCP_KEEPIDLE` is missing), `TCP_KEEPINTVL`, `TCP_KEEPCNT`; no user timeout.
  - **Windows:** `SO_KEEPALIVE` only, with the system's timings.

  Wherever keepalive is weaker, the read timeout (C4) remains the backstop. The
  harness is run on Linux here, and CI runs on Linux.
  - Pros: no platform crashes; best effort elsewhere.
  - Cons: detection speed differs by platform; the README says so.

## Not in this plan

- A "waiting for the model" indicator during the silent gap before the first token
  (load plus prompt evaluation, up to minutes). It would make long waits feel less
  like a hang, but it's display work separate from detecting failure.
- Per-request timeouts, such as a longer read timeout for a task with a large
  `num_ctx`. httpx supports per-request timeouts, but `ollama`'s `chat()` doesn't
  pass one through.
- Retrying a failed request. A retry of a long prompt repeats minutes of work; the
  user decides.

## Open question

- **P1. May V2 drop packets to jebel for a minute, to show C1 working live?** This
  needs root on this machine, so you would run two commands during a request:
  - `sudo iptables -I OUTPUT -d <jebel address> -p tcp --dport 11434 -j DROP`
  - and afterwards, `sudo iptables -D OUTPUT -d <jebel address> -p tcp --dport 11434 -j DROP`

  Nothing changes on jebel; Ollama finishes or drops the request on its own.
  Default if unanswered: V2 skips this step, and C1 is shown by V1's socket test
  only, which the plan will say. **Answered 2026-12-22: skip it.** Dead-peer
  detection is shown by V1's tests: the options on the live socket, and the
  `ETIMEDOUT` message.

## Stages

One stage = one branch = one PR, squash-merged before the next starts, with tests
for what it adds, as in the earlier plans.

### V0: nothing left to probe

The facts V1 depends on were probed while writing this plan (see "Probed locally"):
- the transport's socket options reach the socket through `ollama.AsyncClient`
- `ReadTimeout` is raised for a silent server and for a stalled stream
- `ConnectTimeout` is not a `ConnectError`

The probe script moves into `tools/probe_client_timeouts.py` in V1, kept like R0's
probe. So V0 needs no PR of its own.

### V1: timeouts, keepalive and messages (C1–C8)

- `config.py`: `connect_timeout_s`, `read_timeout_s` and `dead_server_after_s` on
  `OllamaConfig`, with load checks; the shipped config regenerated.
- `client.py` (new; as built, rather than in `tether.py`):
  `new_async_ollama_client(ollama_config)` and `keepalive_options`; `yoke.py` passes
  `config.ollama`.
- `command_logic.py`: the C6 messages. As built, the handler's bare `print()`
  before each error line is dropped: since U2 the stream ends its own line, so it
  only added a blank line.
- `tools/probe_client_timeouts.py`.
- README:
  - the three settings and what each guards against
  - the silent wait before the first token being normal, with jebel's numbers
  - raising `read_timeout_s` for very large `num_ctx`
  - platform notes (C8)

Tests (`tests/test_client_timeouts.py`; the local servers are asyncio servers on
`127.0.0.1`, port 0):
- **config:**
  - the defaults
  - `null` accepted for `read_timeout_s` and `dead_server_after_s`
  - zero, negative or non-numeric values exit 2 with one line
- **options:**
  - `keepalive_options(60)` gives the five Linux options with 30, 10, 3 and 60000
  - a stand-in `socket` module without `TCP_KEEPIDLE` but with `TCP_KEEPALIVE` uses
    the latter
  - one with only `SO_KEEPALIVE` gives that alone
  - `None` gives no options
- **on the socket** (Linux only, skipped elsewhere): the transport from
  `new_async_ollama_client` gives a live connection whose socket reads back those
  values. Read through httpx's public `response.extensions["network_stream"]`, not
  pool internals.
- **read backstop:**
  - with `read_timeout_s` 0.2 against a silent server, `?` prints exactly one line,
    `error: no response from ollama at ... for 0.2 s; ...`, and returns failure
  - `list-models` does the same
- **stalled stream:** a server that sends one chunk and then goes silent. The chunk
  is shown, then the error line starts on its own line (U2), and the raw log
  records `failed: ReadTimeout`.
- **connect timeout:** the fake raising `httpx.ConnectTimeout` gives
  `cannot reach ollama at ...`.
- **keepalive failure:** the fake raising `httpx.ReadError` caused by
  `OSError(errno.ETIMEDOUT, ...)` gives `lost connection ... no answer for 60 s`;
  other `ReadError`s keep the generic line.
- **normal use:** a server that waits 1 s and then answers, with
  `read_timeout_s` 5 and `dead_server_after_s` 2, succeeds. A silent wait longer than
  the keepalive idle time isn't an error while the peer answers probes (loopback
  always does).

### V2: live check on jebel

Before starting, check jebel's 65/65 W limits and `free -g`.
- **Long silent waits still succeed:** with the defaults (keepalive at 60 s),
  - `? Reply with one word: hello` from a cold start (a load of about 70 s with no
    bytes; keepalive probes go out and are answered)
  - the `summarise-code` task over `src/` (about 7 minutes of prompt evaluation
    with no bytes)

  Both finish normally.
- **A wrong port:** gives `cannot reach` at once; a non-answering address on the
  LAN (an unused IP, from a local config) gives `cannot reach` within 10 s.
- **Dead peer (only if P1 allows):** during `? Write a 300-word essay about
  rivers`, add the drop rule. Within about 60–70 s, expect
  `lost connection ... no answer for 60 s`; then remove the rule, and check that
  `? hello` works again.

Record the transcript in the PR and in this plan; mark the plan finished; update the
handover.

## Coverage

| Problem | Decisions | Stage |
| --- | --- | --- |
| the server's machine vanishes mid-request (U4) | C1, C2, C8 | V1 (options on the socket), V2 (P1) |
| the server doesn't accept connections | C3 | V1, V2 |
| the server's process hangs, its machine up | C4 | V1 |
| unclear or wrong messages | C6 | V1 |
| long legitimate waits must not fail | C1, C4 | V1 (normal use), V2 |

## V2 result (2026-12-22, jebel)

Run with the defaults (`connect_timeout_s` 10, `read_timeout_s` 3600,
`dead_server_after_s` 60). jebel's power limits read 65/65 W, 29 GB was available
before the run, and nothing was loaded.

| Check | Seen |
| --- | --- |
| `? Reply with one word: hello`, cold | a 57 s load, then 12 s of prompt evaluation: about 70 s with no bytes, longer than the 30 s keepalive idle time. Answered `hello`, `done_reason` stop, no error |
| `! summarise-code yoke-r3` (39 files, 21,640 prompt tokens) | 437 s of prompt evaluation with no bytes, then 3,386 tokens over 1,192 s; `done_reason` stop, `output.md` written, no error. The session ran from 14:57:47 to 15:26:28 and exited 0 |
| `list-models` against jebel on a port with no server (11999) | `error: cannot reach ollama at jebel.local:11999`, after 0.5 s |
| `list-models` against an unused LAN address (192.168.1.250) | `error: cannot reach ollama at 192.168.1.250:11434`, after 3.5 s; the address lookup on the LAN fails before the 10 s connect timeout |

So the long silent waits that are normal here still succeed. Detecting a dead peer
was not run live (P1); it is covered by V1's tests: the options read back from the
live socket, and the `ETIMEDOUT` message.

Afterwards jebel had 7 GB available and no swap.

