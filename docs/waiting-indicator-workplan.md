# Workplan: show that the harness is waiting for the model

**Owner's answer, 2026-12-23: build it; J1 as proposed.**

**Status: finished 2026-12-23.** B1 #35, B2 #36 (the live check below, and one fix).

Between sending a request and its first token, Ollama sends nothing, and the
harness shows nothing. On jebel that gap is about a minute for a model load, plus
the prompt evaluation: 7 minutes for the 21,640-token `summarise-code` prompt, and
longer for larger contexts. The client-timeout plan made a dead server fail within
a minute, but a long healthy wait still looks like a hang. This plan shows, while
the harness waits, what it is waiting for and for how long.

It is the first item of the client-timeout plan's "Not in this plan" list.
Decisions are numbered **A1–A8**, stages **B1–B2** and open questions **J1**,
letters no earlier plan uses.

## What was checked while writing this plan

### Where the gap is

- `tether.prompt` calls `await client.chat(..., stream=True)`. In `ollama` 0.6.5
  that returns an async generator at once (`return inner()`); the HTTP request is
  only sent, inside `self._client.stream(...)`, on the first iteration.
- So the whole silent gap is the **first step of the `async for`** over the stream.
- After the first chunk, chunks come every fraction of a second, thinking
  included (S8, R3, U4).

### What the server says during the gap (probed on jebel, 2026-12-22)

A cold request for `qwen3.6:35b-a3b_think-code`, with `/api/ps` polled every 2 s
(`tools/probe_ps_during_load.py`):

| Time | `ps` |
| --- | --- |
| 0.0 s | empty |
| 55.7 s | first byte of the reply |
| 56.2 s | the model, with `context_length` 32768 and an `expires_at` |

So **the model is not listed while it loads.** It appears once loaded, which, for
a short prompt, is also when the first token comes. The harness can therefore tell
the two phases apart from `ps`:
- **loading the model:** not listed, or listed with a different context; the
  latter is a reload, which R0 confirmed happens when `num_ctx` changes
- **reading the prompt:** listed with the request's context

Not checked, and not needed for the design: whether a reload removes the old `ps`
entry at once or only when the new runner starts. Either way the phase reads
"loading" until the model is listed with the right context, or, if the request
sets no `num_ctx`, until it is listed at all.

### Durations seen (for the wording and the tests)

| Gap | Seen |
| --- | --- |
| model load, cold | 57 s, 56 s, 60–70 s |
| prompt evaluation, cold, 878 tokens | 12 s |
| prompt evaluation, 21,640 tokens | 437 s |
| prompt evaluation, warm cache (tool rounds) | 1.5–1.8 s |

### The terminal

- `rich.status.Status(text, console=..., spinner=..., refresh_per_second=...)`
  draws a spinner and one line, redrawn in place, and erases it when stopped
  (`transient`).
- The stream itself is printed with `print()` (U2's `StreamPrinter`), not through
  rich, so the status must be stopped **before** the first chunk is printed.

## Decisions

Each is settled here, with the alternatives weighed. Any can be reopened before its
stage starts.

### A1. A live status line while waiting, erased when the reply starts

- **Chosen:**
  - while waiting for the first chunk, one line, redrawn in place:
    `⠋ waiting for qwen3.6:35b-a3b_think-code: loading the model, 0:42`
  - at the first chunk, or on an error or Ctrl-C, the line is erased, and the
    stream, the error or `cancelled` starts where it stood
  - nothing about the wait is left in the scrollback; A6 adds a line about it
    afterwards
  - Pros: the user sees at once that the harness is alive, what it's doing, and how
    long it has been; a clean scrollback.
  - Cons: only works on a terminal (A3); one more thing drawn while asynchronous
    work runs.
- Alternative: **a printed line every 30 s** (`still waiting for the model, 1:30`).
  - Pros: works when piped; simple.
  - Cons: the lines pile up in the scrollback (fifteen of them for a 7-minute
    prompt); 30 s between signs of life is still long.
- Alternative: **a dot every few seconds.**
  - Pros: minimal.
  - Cons: says nothing about what is being waited for; leaves a line of dots.

### A2. The phase comes from polling `ps` every 2 s

- **Chosen:** while the status is shown, a task calls `client.ps()` every 2 s and
  sets the phase:
  - `loading the model`: the model isn't listed, or is listed with a context
    different from the request's `num_ctx`
  - `reading the prompt`: it is listed with the request's context, or, if the
    request sets no `num_ctx`, with any context

  If `ps` fails, the phase stays as it was and the elapsed time keeps running: the
  request itself reports a dead server (client-timeout plan). The task is cancelled
  with the status.
  - Pros: tells a load from a long prompt, which is the question a user has during
    a long wait; cheap (`ps` answers in milliseconds, even during a load, as the
    probe showed).
  - Cons: a request to the server every 2 s during a wait; it relies on `ps` not
    listing a model while it loads, which the probe shows for Ollama 0.40.25 but
    no document promises. If that changes, the phase reads "reading the prompt"
    early; the elapsed time is still right.
- Alternative: **elapsed time only.**
  - Pros: no server calls; nothing to go stale.
  - Cons: "waiting, 3:10" doesn't say whether the wait is nearly over.
- Alternative: **`ps` once, before the request** (loaded or not).
  - Pros: one call.
  - Cons: can't see the load end, so it says "loading" for the whole wait.

### A3. Only on a terminal, and it can be turned off

- **Chosen:**
  - the status is drawn only when the console is a terminal
    (`console.is_terminal`)
  - piped output (scripts, test drivers, `tee` into a file) shows nothing extra and
    makes no `ps` calls
  - a config switch, `harness.show_waiting` (default `true`), turns it off
    altogether
  - Pros: no control characters in logs; one switch for anyone who dislikes it.
  - Cons: piped runs keep today's silence.
- Alternative: **always on.**
  - Pros: simpler.
  - Cons: spinner frames and cursor codes would fill piped output.

### A4. The status runs around the first read of the stream, and nothing else

- **Chosen:**
  - `tether.prompt` reads the first chunk itself, inside `waiting_status(...)`, an
    async context manager, and then carries on with the rest of the stream as now
  - the context manager:
    - starts the `rich` status (A5's delay first)
    - starts the A2 polling task
    - on exit, whatever the reason (first chunk, error, cancellation), cancels the
      task and stops the status
  - it lives in a new module, `harness/waiting.py`
  - Pros: the status can't outlive the wait, and can't draw over streamed text;
    Ctrl-C and errors leave the terminal clean, because `finally` runs before the
    one handler prints; the stream loop barely changes.
  - Cons: the first read is handled apart from the loop (a few lines).
- Alternative: **wrap the whole stream, and stop the status at the first chunk
  inside the loop.**
  - Pros: no separate first read.
  - Cons: the stop is then one branch among many in the loop, which is easy to
    break; the status and the printing overlap if a branch is missed.

### A5. Short waits show nothing: the status appears after 1 s

- **Chosen:** the status is drawn only if no chunk has arrived after 1.0 s.
  - A warm tool round (first token in 1.5–1.8 s) shows it briefly.
  - A reply already streaming never shows it.
  - Pros: no flicker for quick replies; every wait long enough to wonder about is
    covered.
  - Cons: a second of silence remains, which is short enough not to matter.
- Alternative: **draw it at once.**
  - Pros: simplest.
  - Cons: a flash of the spinner before every quick reply.
- Alternative: **a longer delay (5 s).**
  - Pros: never shows in warm tool rounds.
  - Cons: five silent seconds before the first sign of life on a cold load.

### A6. Afterwards, the stats say how long the load took

- **Chosen:** when the reply's `load_duration` is at least 1 s, a third stats line
  follows the two that exist: `model loaded in 57.4 seconds`.
  - The value is already in `PromptStats.load_duration_s` and in `stats.json`.
  - The prompt-evaluation time is already in the first stats line, so together they
    account for the whole wait.
  - Pros: the scrollback explains a long wait after the status line is gone; no new
    data.
  - Cons: one more line after cold requests.
- Alternative: **leave the stats as they are.**
  - Pros: no change.
  - Cons: the load time, the largest part of a cold wait, is only in `stats.json`.

### A7. No time estimate, for now

- **Chosen:** the status shows elapsed time, not time remaining.
  - Pros: never wrong.
  - Cons: during a long prompt evaluation the user doesn't know how much is left.
- Alternative: **estimate the remaining evaluation time** from the prompt size
  (characters ÷ 4 tokens) and the last run's prompt-evaluation speed in
  `stats.json`.
  - Pros: answers "how much longer".
  - Cons: the speed varies by about 1.5× cold, and by 10× between cold and warm
    cache; a wrong estimate is worse than none. It could come later, once runs show
    how good it is.

### A8. Every request in a tool loop gets its own status

- **Chosen:** each call to `tether.prompt` (each tool round, and the capped final
  request) runs `waiting_status` around its own first read, so a slow round is
  covered the same as the first.
  - Pros: no special cases.
  - Cons: none; A5 keeps quick rounds quiet.

## Open question

- **J1. The wording.** Proposed:
  `⠋ waiting for MODEL: loading the model, 0:42` and
  `⠋ waiting for MODEL: reading the prompt, 3:10`, with elapsed time as `m:ss`
  (`h:mm:ss` past an hour), and the spinner and colours being `rich`'s defaults.
  Default if unanswered: as proposed.

## Stages

One stage = one branch = one PR, squash-merged before the next starts, with tests
for what it adds, as in the earlier plans.

### B1: the status, the phase and the load line (A1–A8)

- `harness/waiting.py`: `waiting_status(console, client, model, settings)`, with
  the delay (A5), the polling (A2) and the terminal check (A3). The poll interval
  and the delay are keyword arguments, so tests can make them short.
- `tether.py`: the first read inside `waiting_status`; the load line in the stats
  (A6).
- `config.py`: `harness.show_waiting`; the shipped config regenerated.
- `tests/fakes.py`: `ps()` can be scripted per call (`running` as a sequence of
  answers), so a test can show the model appearing.
- README: a line in "Output" about the status and the load line; `show_waiting`
  under "Configure".

Tests (`tests/test_waiting.py`). The terminal is a `Console(force_terminal=True)`
writing to a `StringIO`; the fake stream uses `Wait` steps for the gap.
- **The two phases:** a 0.5 s gap with the delay at 0.05 s and polling at 0.05 s.
  - `ps` empty: the output holds `waiting for m: loading the model`.
  - Then `ps` lists the model: it holds `reading the prompt`.
- **The context rule:** with the request's `num_ctx` 8192 and the model listed at
  32768, the phase stays `loading the model`; listed at 8192, it changes.
- **No status for a quick reply:** with no gap, nothing is drawn and `ps` is never
  called.
- **Not a terminal:** a non-terminal console (`RecordingConsole`) draws nothing
  and makes no `ps` calls.
- **Switched off:** with `show_waiting` false, the same.
- **Stopping cleanly:**
  - on the first chunk, the status is stopped (rich's show-cursor code is written)
    before the chunk is printed, and the polling task is done
  - a stream that fails during the gap: the status is stopped, and the error line
    is printed after
  - Ctrl-C (cancellation) during the gap: the status is stopped, no task is left
    running, and `cancelled` follows
- **`ps` failing during the wait:** the status goes on and the elapsed time keeps
  counting; the request's own error still decides the outcome.
- **The load line:**
  - `load_duration` 57.4 s prints `model loaded in 57.4 seconds` after the two
    stats lines
  - 0.2 s prints no such line
- **Tool rounds:** two rounds with a gap each give two statuses.
- **Elapsed format:** `0:42`, `3:10`, `1:02:05`.

### B2: live check on jebel

In a pty, with a local config, after checking jebel's 65/65 W limits and
`free -g`. Then record the transcript in the PR and in this plan, mark the plan
finished, and update the handover.

- **Cold load:** `? Reply with one word: hello` from a cold start.
  - The status shows `loading the model` with the time counting.
  - The thinking rule then replaces it, with nothing left of the status line.
  - The stats end with `model loaded in … seconds`.
- **Long prompt:** `! summarise-code` over `src/`, warm.
  - The status shows `reading the prompt` for several minutes, counting.
  - The reply then streams normally.
- **Tool round:** `? what day of the week is it`. Short waits draw little or
  nothing, and no text is drawn over.
- **Ctrl-C during the wait:** with a cold load (`use-model` to the base model),
  the line is erased, then `cancelled` and the prompt.
- **Piped:** the same `?` with stdin and stdout piped shows no spinner and no
  control codes, and jebel's log shows no `/api/ps` calls from the run.

## Coverage

| Need | Decisions | Stage |
| --- | --- | --- |
| a long healthy wait doesn't look like a hang | A1, A5 | B1, B2 |
| what is being waited for | A2 | B1, B2 |
| no harm to piped output, a way to turn it off | A3 | B1, B2 |
| a clean terminal after the reply, an error or Ctrl-C | A4 | B1, B2 |
| the wait explained afterwards | A6 | B1, B2 |
| tool rounds | A8 | B1, B2 |

## B2 result (2026-12-23, jebel)

Run in an 80×40 pty (a pty driver in the session scratch, as in U4) with the defaults
and `models {"*": {}}`. jebel's power limits read 65/65 W, 29 GB was available,
no swap, and nothing was loaded. Times are from sending each command.

| Check | Seen |
| --- | --- |
| `? Reply with one word: hello`, cold | status at 1.1 s, `loading the model, 0:01`; `reading the prompt, 0:55` at 55.9 s; the thinking rule at 66.8 s; stats end with `model loaded in 54.6 seconds` |
| `! summarise-code yoke-r3`, model loaded | `reading the prompt, 0:01` at 1.2 s, counting to `7:15`; thinking at 435 s; the reply then streamed to the end (prompt back at 1,569 s) |
| `? what day of the week is it` (tool rounds) | a status for each request: `0:12`, then `0:01` and `0:02` for the warm rounds; `Today is Wednesday.` |
| `use-model qwen3.6:35b-a3b`, then `?` and Ctrl-C at 6 s | `loading the model, 0:06`, then the line erased and `cancelled`, the rule and the prompt; exit 0 |
| the same `?` piped (stdin and stdout) | no escape codes and no status text in the output; jebel's log shows one `/api/chat` and no `/api/ps` from the run; `model loaded in 50.9 seconds` printed |

Every status ended the same way in the raw transcript: show-cursor, cursor up one
line, erase line, and the rule (or `cancelled`) written in its place. Nothing of it
was left on screen.

**One fix, in #36.** In the tool-round check the line read `loading the model` for
0.2 s although the model was loaded: the phase started as "loading" and the first
`ps` answer came just after the line was drawn. Now the line is drawn only after the
first `ps` answer (or failure), so a loaded model goes straight to
`reading the prompt`. Test: `test_a_loaded_model_never_shows_loading`.
