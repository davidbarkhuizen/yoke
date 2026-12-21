# Workplan: resolving the code review of 2026-12-21

This plan fixes every finding in [`code-review-2026-12-21.md`](code-review-2026-12-21.md)
(“the review”): the blocker, findings 2–34, the duplicated-code items D1–D13 and the
dead code. It is written against `main` at `4982a2f`, the commit that added the review.

Finding numbers (1–34) and the review's duplicated-code IDs (D1–D13) are the review's.
This plan's own decisions are numbered **W1–W14**, its stages **S0–S7** and its open
questions **O1–O3**, so they don't clash with the review's IDs.

## Ground rules

- **One stage = one branch = one pull request**, squash-merged into `main` before the
  next stage branches from an up-to-date `main`. Stages are not stacked.
- **Every stage adds tests for what it fixes.** No fix counts as done without a test
  that would fail on the old code, except where a stage says why it can't have one.
- **The full suite must pass on every PR.** From S0 on, CI runs it (see the CI
  decision, W2).
- **No behaviour change beyond the findings.** Features the specification lists but
  that were never built (finding 33) are recorded, not built (see W14).
- **Tests don't need a running Ollama server.** They use a fake client (W1). A live
  smoke test closes the plan (S7) and depends on open question O1.

## What was checked while writing this plan

- `src/harness/tether.py` really fails to compile (`SyntaxError: with Barry as BDFL,
  use '<>' instead of '!='`). Findings 2, 3 and 7 were checked against the source.
- **Finding 17 is confirmed**, no longer unverified. In `ollama` 0.6.5 (current on
  PyPI on 2026-12-21; `httpx` 0.29.0), `AsyncClient._request_raw` catches
  `httpx.ConnectError` and raises the built-in `ConnectionError` in its place
  (`ollama/_client.py:768-769`). The `except httpx.ConnectError` in `tether.py:139`
  therefore never runs. Connection failures reach `command_logic.py:13` instead.
- **For finding 16:** `AsyncClient.ps()` is public in `ollama` 0.6.5, so `ps` can use it.
- The repo has **no CI** and **no tests**. It is **public** on GitHub, so GitHub
  Actions minutes are free.
- **Nothing here runs Ollama.** There is no `ollama` binary and nothing listens on
  `localhost:11434` on the development machine, which is why O1 exists.
- Local Python is 3.14.4.

## Decisions

Decisions W1–W14 are settled here, with the alternatives weighed. Any of them can be
reopened before its stage starts.

### W1. Tests use a fake Ollama client

- **Chosen: a fake `AsyncClient`.** It sits in `tests/fakes.py` and replays scripted
  `ChatResponse` streams (content, thinking, tool calls, `done` with stats), and it
  can be told to raise `ConnectionError`.
  - Pros: fast and deterministic; runs in CI; can produce the cases that are hard to
    get from a real model (a model asking for a tool that doesn't exist, endless tool
    calls, a mismatched model name).
  - Cons: it only fakes the client's behaviour. Changes in `ollama` itself are caught
    only by pinning the version (W10) and by the live smoke test (S7).
- Alternative: **tests against a live Ollama server.**
  - Pros: real behaviour.
  - Cons: slow; the results depend on the model; can't run in CI; there is no server
    here (O1).
- Alternative: **mocking with `unittest.mock`.**
  - Pros: no extra file.
  - Cons: a stream of responses is awkward to describe with mocks, and mocks drift
    from the real types. The fake builds real `ollama` types (`ChatResponse`,
    `Message.ToolCall`).

### W2. CI on GitHub Actions from S0

- **Chosen:** a workflow runs on every push and pull request. It installs the pinned
  requirements on Python 3.14, runs `python -m compileall -q src` and then `pytest`.
  - Pros: catches the class of bug behind the blocker on every PR; free on a public
    repo; makes the merge gate mean something.
  - Cons: a small workflow file to maintain. Merges then wait for CI, about a minute.
- Alternative: **no CI; run the tests locally before each merge.**
  - Pros: nothing to maintain.
  - Cons: relies on memory. The blocker went unnoticed for six months for exactly
    this reason.
- Pyright in CI is left out for now: the code is not yet clean under it, and making
  it clean is a separate piece of work.

### W3. A tool's failure goes back to the model as text starting `error:`

- **Chosen:** `call_tool` returns `str` and never `None`. For an unknown tool, a
  failed call or bad arguments it returns `error: <what happened>` (for example
  `error: divide failed: ZeroDivisionError: float division by zero`, or
  `error: no tool named X; available: a, b, c`), and the result goes back to the model
  as an ordinary tool message. A small `ToolResult` dataclass (`text`, `is_error`)
  carries the flag inside the harness, so the console and `call-tool` can report
  failures honestly. Only `text` goes to the model.
  - Pros: the model can recover. Ollama's tool message has no error flag, so a plain
    prefix is the only signal that works with every model.
  - Cons: the model has to read the prefix; a convention, not a protocol.
- Alternative: **a JSON body such as `{"error": ...}`.**
  - Pros: structured.
  - Cons: tools return plain text when they succeed, so errors would come in a
    different format from successes; no gain for the model.
- Alternative: **raise, and end the query.**
  - Pros: simple.
  - Cons: this is the crash behind findings 3 and 4.

### W4. The tool-call loop is capped, and the cap is configurable

- **Chosen:** a new setting, `harness.max_tool_rounds` in `yoke.config.json`
  (default 10). When the cap is reached the loop stops, prints
  `stopped after N tool rounds`, and returns the last response with `failed=True` and
  `failure_error` set. The run is still written to disk.
  - Pros: a guard against runaway loops, as the best-practice note recommends; a run
    stopped by the cap still leaves its record.
  - Cons: a legitimate long chain of tool calls hits the cap; the setting raises it.
- Alternative: **a fixed constant.**
  - Pros: one less setting.
  - Cons: changing it means editing code.
- Alternative: **cap on total time.**
  - Pros: bounds wall-clock time.
  - Cons: depends on the machine and the model; rounds are the quantity that actually
    runs away.

### W5. Files the model writes outside `files/` are refused, not repaired

- **Chosen:** for each extracted file, refuse it if its path is absolute, if
  `(files_folder / path).resolve()` is not inside `files_folder.resolve()`, or if it
  contains a NUL character. A refused file is reported (`refused: <path> (outside
  files/)`); the other files are still written. The check is one function,
  `safe_child_path(root, relative) -> Path | None`, in `common/file_utils.py`.
  - Pros: no guessing about intent; symlink escapes are caught by `resolve()`; easy
    to test.
  - Cons: a model that wrote `/src/app.py` meaning `src/app.py` loses that file.
    It's reported, so the user can see it.
- Alternative: **cleaning up the path** (dropping a leading `/` and any `..`).
  - Pros: keeps more files.
  - Cons: rewrites what the model asked for in ways nobody sees, and cleaning up
    paths is a classic source of escape bugs.

### W6. Extracted file blocks are closed by a fence of matching length

- **Chosen:** this follows CommonMark. The parser records the opening fence's
  character and length and closes the block only on a line made of that character,
  at least that many times, and nothing else apart from whitespace. The renderer
  opens with one more backtick than the longest run of backticks in the content
  (at least three), so a round trip is exact.
  - Pros: standard behaviour; fixes extraction and rendering together; a round-trip
    test covers both.
  - Cons: if a model closes a four-backtick block with three backticks, the block
    runs on to the end of the output. CommonMark readers behave the same way.
- Alternative: **a markdown library** (for example `markdown-it-py`).
  - Pros: complete CommonMark.
  - Cons: a new dependency for one small rule; the `**`path`**` marker convention
    would still need custom code.
- Also chosen: `~~~` fences are accepted as well as backticks, because they cost
  nothing extra and models do produce them.

### W7. Run folders: one format, and never reused

- **Chosen:** one helper, `new_run_folder(root: Path) -> Path`, in a new module
  `harness/run_folder.py`. It creates `root/YYYYMMDD/HHMMSS` with
  `mkdir(parents=True, exist_ok=False)`. If that folder exists it tries `HHMMSS-2`,
  `HHMMSS-3`, and so on. Tasks, queries and dialogs all use it. The dialog writes
  under `user/dialog/` instead of `user/query/`; it currently borrows the query
  folder, which the review didn't list. `user/dialog/**` is added to `.gitignore`.
  - Pros: fixes findings 12 and 23 and duplicated-code item D2 together; folders
    sort by time; creating the folder is atomic, so two runs can't share one.
  - Cons: the task folder changes from `generated/20261221_101500` to
    `generated/20261221/101500`. Old run folders stay where they are.
- Alternative: **add microseconds to the name.**
  - Pros: unique in practice.
  - Cons: still not guaranteed; worse to read.

### W8. Raw model responses are logged under `log.root_folder`

- **Chosen:** raw streamed responses are appended to
  `<log.root_folder>/YYYYMMDD.log`. Each request starts with a header line giving the
  time, model and command. The log folder comes from the config, is created when
  needed, and is added to `.gitignore`. `prompt()` gets the log path through
  `RawPromptRequest` (a `log_path` field), not from the working directory.
  - Pros: uses the existing setting (finding 20); a separate file per day with a
    separator per request; one place to look.
  - Cons: the raw log is no longer next to each run's output.
- Alternative: **a `raw.log` in each run folder, and remove the setting.**
  - Pros: each run holds everything about itself.
  - Cons: `prompt()` would need the run folder before the run exists, and
    `call-tool` has no run folder; the setting would be deleted rather than fixed.

### W9. `call-tool` reads its arguments as JSON

- **Chosen:** `json.loads` on the rest of the line after the tool name. No arguments
  means `{}`. The result must be a JSON object (a dictionary), or the command prints
  the usage line with an example: `call-tool divide {"dividend": 1, "divisor": 4}`.
  - Pros: matches what models send (the best-practice note: "always parse tool input
    as JSON"); no code runs; `true`/`false`/`null` work, which fixes the
    `True` → `true` crash once input is no longer lowercased.
  - Cons: Python spellings (`{'a': 1}`, `True`) no longer work.
- Alternative: **`ast.literal_eval`.**
  - Pros: accepts Python dictionary literals, so current habits keep working.
  - Cons: rejects `true`/`null`; a second syntax to document; diverges from the
    model's path.

### W10. Dependencies pinned exactly, from one fresh install

- **Chosen:** in S0, install into a fresh `.venv` on Python 3.14 and pin each
  top-level package in `requirements.txt` and `requirements.dev.txt` with `==`
  (taking the versions from `pip freeze`). Transitive dependencies stay unpinned.
  `typing_extensions` imports are replaced with `typing` rather than added as a
  dependency.
  - Pros: findings 16 and 17 can't silently come back with a new `ollama` release;
    CI and local runs install the same versions; simple.
  - Cons: upgrades are manual (one PR that bumps a version and runs the suite).
- Alternative: **a full lock file** (pip-tools or uv).
  - Pros: fully reproducible.
  - Cons: a new tool and workflow for a small project.
- Alternative: **minimum versions only** (`>=`).
  - Pros: picks up fixes automatically.
  - Cons: an `ollama` release can break the harness between two runs of CI.

### W11. The launcher becomes an executable script

- **Chosen:** `yoke` gets the shebang `#!/usr/bin/env bash` and executable mode, and
  is run as `./yoke [command]`. Each command runs in its own process, so its
  functions and variables can't leak into the user's shell, and the function named
  `test` can no longer hide the shell's built-in. Functions are renamed with a
  `yoke_` prefix anyway. `. yoke` keeps working: the script already activates and
  deactivates the virtual environment itself. The usage text names `yoke` and lists
  only real commands. `clean` removes `__pycache__` folders and `.pytest_cache`
  without `sudo` (subject to O3). `test` runs `pytest` from the repo root.
  - Pros: fixes every point under finding 21; no behaviour depends on sourcing.
  - Cons: the README examples change from `. yoke` to `./yoke`.
- Alternative: **keep it sourced and only rename things.**
  - Pros: smallest change.
  - Cons: anything that is defined still leaks into the user's shell.

### W12. One source of defaults, with a test that keeps the shipped config in step

- **Chosen:** the defaults live only in `src/config.py`. `yoke.config.json` stays in
  the repo; commit #3 deliberately ships it. A test asserts that it equals
  `asdict(YokeConfig())`. The README stops repeating the defaults and points to
  `config.py` and the shipped file. Which model is the default is O2.
  - Pros: fixes finding 19 and D4; drift fails CI instead of surprising a user.
  - Cons: changing a default means editing two files, but the test says so.
- Alternative: **stop shipping `yoke.config.json`** (generate it on first run and
  ignore it in git).
  - Pros: one source with no test needed.
  - Cons: undoes a deliberate choice (#3); new users lose a file they can read and
    edit before the first run.

### W13. Tool docstrings are checked by a test, not generated

- **Chosen:** fix the three docstrings and the "returns a float" lines by hand (the
  tools return strings), and add a test that every registered tool's `Args:` names
  equal its parameter names and every parameter has a type annotation. The four maths
  tools stay as separate files.
  - Pros: fixes finding 15 and the drift behind D9; the test protects every future
    tool too; Ollama keeps reading ordinary functions.
  - Cons: the four maths files still look alike.
- Alternative: **a factory that builds the binary maths operations.**
  - Pros: removes the copies.
  - Cons: Ollama builds the schema from `__name__`, the signature and `__doc__`, so a
    factory must set all three by hand, which is fragile; it would also protect only
    the maths tools.

### W14. Unbuilt items in the specification are recorded, not built

- **Chosen:** in S7, `docs/SPECIFICATION.md` gets a status line under each
  objective (built, not built, partly built), as finding 33 describes. Building them
  is feature work for a later plan.
  - Pros: keeps this plan to fixes; the specification stops implying they exist.
  - Cons: the features stay missing.
- Alternative: **build them here.**
  - Pros: closes finding 33 completely.
  - Cons: three features (request settings, semantic context types, cancelling
    mid-response) would land inside a cleanup, with their own design questions.

## Open questions

These are the owner's to answer. None of them blocks S0–S6.

- **O1. Which Ollama server and model should the live smoke test (S7) use?** There is
  no server on the development machine. Until answered, S7 runs everything except
  the live test, and the plan stays open on that item.
- **O2. Which model is the default?** `config.py` and the README say
  `qwen3.6:35b-a3b`; the shipped `yoke.config.json` says
  `qwen3-coderx30b-a3b-16k:latest`, a custom build from
  `setup/model_files/qwen3/qwen3-coderx30b-a3b`.
  - `qwen3.6:35b-a3b` (recommended)
    - Pros: a new user can pull it by name.
    - Cons: not the model the current config uses.
  - `qwen3-coderx30b-a3b-16k:latest`
    - Pros: what is used now.
    - Cons: has to be built from the model file first.
  - If not answered by S6, S6 uses `qwen3.6:35b-a3b` and says so in the PR.
- **O3. What should `./yoke clean` do?** It currently runs `sudo find . -exec touch {} +`,
  which resets timestamps rather than cleaning. If that was deliberate (for example to
  fix clock skew after copying the tree), it should get its own honest name. If not
  answered, S6 makes `clean` remove caches and drops the `touch`.

## Stages

Each stage below gives the findings it closes, the changes file by file, the tests it
adds, and when it counts as done.

### S0 — Get it running, and make sure it stays running

Closes: **1**, **30** (the scaffold; every later stage adds tests), **32**, **25**.

Changes:

1. `src/harness/tether.py`: delete line 1 (`from __future__ import barry_as_FLUFL`).
2. Testing setup:
   - add `pyproject.toml`, holding only the pytest settings:
     `[tool.pytest.ini_options]` with `pythonpath = ["src"]`, `testpaths = ["tests"]`
     and `asyncio_mode = "auto"`
   - create `tests/` at the repo root, with `tests/fakes.py` holding the fake client
     (W1) and `tests/conftest.py` holding fixtures for a recording console and a
     temporary working directory
3. `tests/test_import.py`: import every module under `src/` (found by walking the
   tree), and import every `tool.py` through `load_tools()`.
4. `requirements.txt`, `requirements.dev.txt`: pin the versions from a fresh `.venv`
   (W10). Replace `typing_extensions` with `typing` in `model.py`, `yoke.py` and
   `help.py`.
5. Launcher: in the `test` function, run `python -m pytest` from the repo root
   (`cd src` is no longer needed). The rest of the launcher waits for S6.
6. `.github/workflows/test.yml` (W2): on push and pull request, check out the code,
   set up Python 3.14, install both requirements files, run
   `python -m compileall -q src` and then `python -m pytest`.
7. `pyrightconfig.json`: ignore `user/task/**/files` instead of the old
   `user/specifications/**/files` (finding 25).

Done when: CI passes on the PR; with the deleted line put back, the import test fails
(check once by hand and record it in the PR description); `./yoke` or `. yoke` starts
and prints the help table. The live connection is checked in S7.

### S1 — The tool-calling loop never crashes, and never hides an error

Closes: **3**, **4**, **5**, **6**, **8**, **28**, **29**, D3, D5.

Changes:

1. `src/harness/tool/tool_logic.py`:
   - `call_tool` returns a `ToolResult` (W3)
   - an unknown tool name returns `error: no tool named X; available: ...` instead of
     indexing an empty list
   - arguments that don't fit the function's signature (wrong or missing names,
     caught with `inspect.signature(...).bind`) return an error result before the call
   - an exception from the tool returns `error: <tool> failed: <type>: <message>`
     and still prints the traceback to the console
2. `src/harness/tether.py`:
   - `prompt_and_handle_tool_calls` sends `result.text`, never `str(None)` (finding 4)
   - cap the rounds (W4): add a `HarnessConfig` with `max_tool_rounds: int = 10` to
     `YokeConfig`, and pass it in from the commands (they already hold `config`)
   - line 148: change the condition to `len(rsp_content_text) != 0` (finding 6)
   - build `system_message` only when there is a system prompt (finding 28)
   - drop the separate `tools` parameter and use `rq.tools` everywhere, so the first
     request and the follow-up requests send the same tools (D3); update the three
     callers
3. `src/harness/tool/tool_registry.py`:
   - `load_tools` raises `ValueError` naming any tool name that appears twice
     (finding 29)
   - delete `tools_for_tag` (D5)
4. `src/harness/command/commands/call_tool.py` (finding 8):
   - parse the arguments as JSON (W9); no arguments means `{}`
   - with no tool name, print the usage line
   - return `not result.is_error`
   - remove the five unused imports (part of the dead-code list)

Tests (`tests/test_tool_logic.py`, `tests/test_tether.py`, `tests/test_call_tool.py`):

- an unknown tool name gives an error result and the run continues
- `divide` with divisor 0 gives an error result whose text names `ZeroDivisionError`
- wrong argument names give an error result, and the tool function is not called
- the fake client asks for a tool every round: the loop stops after
  `max_tool_rounds` rounds with `failed=True`
- the model receives the error text in a tool message: check the fake client's
  recorded messages
- `call-tool get_current_date_time` with no arguments succeeds
- `call-tool divide {"dividend": 1, "divisor": 0}` returns `False`
- `call-tool x {not json}` prints the usage line and doesn't raise
- `call-tool x {"flag": true}` passes `True` to the tool
- two tools with the same name make `load_tools` raise
- the follow-up requests are sent the same tools as the first request

Done when: the tests above pass, and no path from a model's tool call to
`call_tool` can raise past `prompt_and_handle_tool_calls`.

### S2 — Files in and out of the model are complete and stay in their folder

Closes: **9**, **10**, **11**, **34**, D6, D13, the docstring in finding 27.

Changes:

1. `src/common/file_utils.py`: add `safe_child_path(root, relative)` (W5).
2. `src/harness/task/task_logic.py`, `write_prompt_response_elements_to_disk`:
   - write each extracted file through `safe_child_path`, reporting each refused path
   - store which paths were refused, so the console report and the return value say
     what was not written
3. `src/markdown/parse.py`:
   - closing fences must match the opening fence (W6), and `~~~` fences are accepted
   - the docstring says the function returns `TextFile` objects (finding 27, second
     point)
4. `src/markdown/render.py`, `markdown_file_block_for_text_file`: open with a fence
   longer than any run of backticks in the content (W6).
5. `task_logic.py`, `load_user_prompt_for_task_from_disk` (finding 11):
   - glob `files/**/*` with `recursive=True`, keep regular files only, sort the paths
   - list skipped binary files by name on the console (finding 34)
6. `task_logic.py`, `load_system_prompt_for_task_from_disk`: drop the
   `os.path.exists` pre-check and keep only the `try`/`except` (D6).
7. `task_logic.py`, `context_file_block_for_text_files`:
   `"\n".join(markdown_file_block_for_text_file(f) for f in text_files)` (D13).

Tests (`tests/test_markdown_files.py`, `tests/test_task_files.py`):

- these paths are all refused and nothing is written outside `tmp_path`: `../x`,
  `../../etc/x`, `/tmp/evil`, `a/../../x`, a symlink inside `files/` pointing outside,
  and a path containing a NUL
- `a/b/c.py` is written
- round trip: render → parse gives back exactly the original files, for content with
  ``` blocks, with ```` blocks, with `~~~` blocks, and with a trailing newline
- the review's exact counterexample (`intro\n```python\nx=1\n```\nafter`) now comes
  back whole
- `Makefile`, `LICENSE` and `dir/Dockerfile` are picked up; the order is sorted and
  stable; a binary file is skipped and named

Done when: the tests above pass, and a task run against the fake client, whose output
holds a markdown file containing a code block, extracts the complete file.

### S3 — Input reaches the commands unchanged, and commands check their arguments

Closes: **2**, **18**, **31**, D7, D8.

Changes:

1. `src/harness/yoke.py`, `runloop`:
   - strip the line but don't lowercase it; lowercase only the command token when
     matching (finding 2); `exit` and `quit` are matched case-insensitively
   - remove the `try`/`except` around `split` and the `case []` branch (dead code)
   - split with `str.split()`, which drops empty tokens by itself
2. Ctrl-D and Ctrl-C (finding 18, second point):
   - `runloop` treats `EOFError` at the prompt as `exit`
   - `yoke()` keeps its `finally: await client.close()` but no longer prints the
     traceback and re-raises; `entrypoint.py` prints a single traceback for anything
     unexpected and exits with code 1
3. `src/config.py` (finding 18, first point): catch `json.JSONDecodeError` and
   `dacite` errors, print `yoke.config.json is invalid: <reason>` and exit with
   code 2. A missing file still creates the defaults.
4. Arguments (finding 31):
   - `?` with no text prints its usage line
   - `use-model X` checks `X` against `client.list()`; an unknown name prints the
     available models and keeps the current one
   - if the server can't be reached, `use-model` refuses to switch and says so
   - `switch_model` loses its constant `True` return value
   - `list-models`, `list-tasks`, `list-tools`, `ps` and `help` print their usage line
     when given arguments
5. Names and usage strings:
   - remove the `name` property, which is never read, from `abstract.py` and the four
     commands that override it (D7)
   - every `usage` string starts with `self.command` (D8)

Tests (`tests/test_runloop.py`, `tests/test_config.py`, `tests/test_commands.py`):

- `? What Is X` reaches the command as `["What", "Is", "X"]`
- `USE-MODEL Foo` matches `use-model` and passes `Foo` through unchanged
- `EOFError` from `input` ends the loop cleanly
- invalid JSON in the config exits with code 2 and prints one line, no traceback
- `?` alone prints the usage line and makes no request to the fake client
- `use-model nope` keeps the old model
- each listing command, given an argument, prints its usage line

Done when: the tests above pass, and no command raises past `execute_harness_command`
for any input a user can type.

### S4 — Every run gets its own folder, and the log goes where the config says

Closes: **12**, **20**, **23**, D2.

Changes:

1. New `src/harness/run_folder.py` with `new_run_folder(root)` (W7).
2. `task_logic.py:202`, `query.py:32-37`, `dialog.py:44-49`: call it.
   - tasks: `user/task/<spec>/generated/`
   - queries: `user/query/`
   - dialogs: `user/dialog/`
3. One function writes a run's results: `write_prompt_response_elements_to_disk`,
   renamed `save_run(console, rsp, root) -> Path`. It creates the folder, writes the
   files, and returns the folder, which the command prints (D2).
4. Raw log (W8): `RawPromptRequest` gets a `log_path` field; `tether.prompt` appends
   to it with a header line; commands get the path from
   `config.log.root_folder`. Remove the hard-coded `log.log`.
5. `.gitignore`: add `user/dialog/**` and `log/`.

Tests (`tests/test_run_folder.py`, `tests/test_logging.py`):

- two calls to `new_run_folder` in the same second give two different folders, the
  second ending in `-2`; with the clock frozen, ten calls give ten folders
- query, dialog and task runs all produce `<root>/YYYYMMDD/HHMMSS[-n]/output.md`
  (fake client, temporary directory)
- the raw log goes to `<log.root_folder>/YYYYMMDD.log`, and two requests appear
  under two header lines
- no `log.log` appears in the working directory

Done when: the tests above pass.

### S5 — Talking to Ollama through its public API, with consistent numbers

Closes: **7**, **13**, **16**, **17**, **22**, D1, D11.

Changes:

1. `src/harness/command/commands/ps.py`: `await self.client.ps()` (finding 16).
2. Connection errors (finding 17):
   - delete the `except httpx.ConnectError` in `tether.py`; with the pinned `ollama`
     it can never fire
   - `command_logic.py` remains the one handler, and it prints
     `cannot reach ollama at host:port`
   - `tether.prompt` catches `ConnectionError` only to write the log and mark the
     response failed, then raises it again
   - the `httpx` import goes from `tether.py`
3. `src/model/model.py`:
   - `tokens_in_per_second` returns `0`, not `9` (finding 7)
   - `load_duration_ms` becomes `load_duration_s`, divided by `1e9` (finding 22); the
     `stats.json` key changes, which the PR notes
4. `tether.py` (D11): move `safe_get` and `safe_divide` to module level, as one
   function `prompt_stats_from_chat_response(model, chat_response) -> PromptStats`
   - `None` and missing fields count as 0 throughout
   - `done_reason` is read with `.get`
5. Model tables (D1, finding 13): new `src/harness/command/model_table.py` with
   `model_table(models, exclude, key_map, alignment) -> str`; `list-models` and `ps`
   both call it.
   - sizes are shown to one decimal place, in GB from 1 GiB up and in MB below
   - the differing key maps and alignments become arguments, so each command's
     current look is kept on purpose rather than by accident

Tests (`tests/test_stats.py`, `tests/test_model_table.py`, `tests/test_connection.py`):

- a zero `prompt_eval_duration` gives 0 tokens per second
- `load_duration_s` is in seconds
- a final chunk without `done_reason` doesn't raise
- a 600 MB model shows `600.0 MB`, and a 4.7 GiB model shows `4.7 GB`
- `list-models` and `ps` produce the same table for the same models
- the fake client raises `ConnectionError`: the console shows the one message, the
  command returns `False`, and the raw log still records the request
- `ps` calls `client.ps()` (the fake records it)

Done when: the tests above pass, and `grep -rn "_request\|ConnectError" src` finds
nothing.

### S6 — One look, one set of defaults, an honest launcher

Closes: **14**, **15**, **19**, **21**, **24**, **26**, D4, D9, D10, D12.

Changes:

1. `src/markdown/render.py`, `dict_list_to_markdown_table` (finding 14): escape `|`
   as `\|` and turn newlines into spaces in every cell; headers get the same
   treatment.
2. Tool docstrings (finding 15, D9, W13):
   - fix the `Args:` in `subtract`, `divide` and `get_day_of_week`
   - change "returns ... as a float" to "as a string" in the four maths tools
   - `search_internet` (finding 26): drop the two `print`s and return
     `json.dumps(response)`
3. One way to show things (finding 26, D10, D12):
   - add `display_error(console, message)` and `display_rule(console, char="-")` to
     `markdown/display.py`, and use them for every error and separator
   - every error reads `error: <message>`
   - streamed model output keeps using `print`, because it has to appear token by
     token; everything else goes through the console
   - the separator strings become constants in `markdown/display.py`
4. Defaults (finding 19, D4, W12):
   - `config.py` is the one source of defaults; the default model is O2's answer
   - `yoke.config.json` is made equal to `asdict(YokeConfig())`, including the new
     `harness` section from S1
   - in `config.py`, plain defaults replace `field(default_factory=lambda: "...")`
     for strings and integers, and `Config(cast=[Enum])` goes (dead code)
5. Launcher (finding 21, W11, O3):
   - shebang `#!/usr/bin/env bash`, file mode `755`
   - functions named `yoke_*`
   - the usage text says `./yoke [ arp-scan | clean | help | install | test ]`, and
     with no command it runs the harness
   - `clean` as O3 decides
6. README (finding 24 and the rest):
   - `./yoke` in the examples
   - which tools each mode gets: `?` all of them, `dialog` the `LLM` and `TEMPORAL`
     tools, tasks none
   - the new run-folder layout and the log file
   - the `harness.max_tool_rounds` setting
   - "Configure" points to `config.py` and the shipped file instead of repeating the
     defaults
   - the test command

Tests (`tests/test_render.py`, `tests/test_tool_docs.py`, `tests/test_config.py`):

- `[{"a": "x|y"}]` renders one cell whose text is `x|y`; check by counting
  unescaped `|`
- every registered tool's docstring `Args:` names equal its parameter names, and
  every parameter is annotated (W13)
- the shipped `yoke.config.json` equals `asdict(YokeConfig())` (W12)
- `bash -n yoke` passes (a syntax check, run in CI)

Done when: the tests above pass; `./yoke help` prints the corrected usage text; the
README examples match the code.

### S7 — Dead code, the last loose ends, and a closing check

Closes: **27** (first point), **33**, the dead-code list; then the live check.

Changes:

1. Dead code, as listed in the review:
   - delete `OllamaModel`, `display_markdown`, `write_lines_to_text_file_async` and
     `ListToolsCommand.__init__`
   - any of these that earlier stages already removed are crossed off, not done twice
2. `ChatRole.ASSISTENT` becomes `ChatRole.ASSISTANT`, everywhere it is used (finding 27).
3. `docs/SPECIFICATION.md`: a status line under each objective (W14).
4. A closing check: go through the review's findings 1–34 and D1–D13 and record next
   to each, in this workplan's coverage table, the PR that closed it and the test
   that covers it.
5. Live smoke test (depends on O1), against the agreed server and model:
   - start the harness and run `list-models`, `ps`, `? what day of the week is it?`
     (the model uses a tool), `call-tool divide {"dividend": 1, "divisor": 0}`, and
     one task (`! summarise-code yoke`)
   - check the run folders, the log file and the extracted files
   - record the transcript in the PR

Done when: the coverage table is complete; the live smoke test passes, or, if O1 is
still open, that one item is left open in this workplan.

## Coverage

Every item in the review, and the stage that closes it.

| Item | Short label | Stage |
| --- | --- | --- |
| 1 | `tether.py` does not compile | S0 |
| 2 | all input lowercased | S3 |
| 3 | unknown tool name crashes | S1 |
| 4 | tool failures sent as `"None"` | S1 |
| 5 | unbounded tool-call loop | S1 |
| 6 | condition always true | S1 |
| 7 | 9 instead of 0 | S5 |
| 8 | `call-tool` problems | S1 |
| 9 | model writes files anywhere | S2 |
| 10 | extracted files cut short | S2 |
| 11 | extensionless input files skipped | S2 |
| 12 | runs in the same second collide | S4 |
| 13 | small models shown as `0 GB` | S5 |
| 14 | `\|` breaks tables | S6 |
| 15 | tool docstrings don't match | S6 |
| 16 | `ps` uses a private method | S5 |
| 17 | connection errors handled twice | S5 |
| 18 | startup and exit errors | S3 |
| 19 | three default models | S6 |
| 20 | `log.root_folder` unused | S4 |
| 21 | launcher problems | S6 (the `test` function in S0) |
| 22 | mixed time units | S5 |
| 23 | different run-folder formats | S4 |
| 24 | tool sets per mode undocumented | S6 |
| 25 | pyright ignores a missing folder | S0 |
| 26 | mixed error formats and output | S6 |
| 27 | typos and stale text | S2 (docstring), S7 (`ASSISTENT`) |
| 28 | unused `system_message` | S1 |
| 29 | no check for duplicate tool names | S1 |
| 30 | no tests | S0, then every stage |
| 31 | no argument validation | S3 |
| 32 | dependencies | S0 |
| 33 | unbuilt specification items | S7 (recorded, W14) |
| 34 | binary inputs skipped silently | S2 |
| D1 | model-table code | S5 |
| D2 | run-folder code | S4 |
| D3 | tool list passed twice | S1 |
| D4 | config defaults written three times | S6 |
| D5 | `tools_for_tag` | S1 |
| D6 | system-prompt check twice | S2 |
| D7 | unused `name` property | S3 |
| D8 | hard-coded usage strings | S3 |
| D9 | copied maths tools | S6 (by test, W13) |
| D10 | error display by hand | S6 |
| D11 | `safe_get` / `safe_divide` per chunk | S5 |
| D12 | scattered separators | S6 |
| D13 | split and rejoin that does nothing | S2 |
| — | dead code | S1 (imports), S3 (`runloop`), S6 (`config.py`), S7 (the rest) |

## Order and size

The stages run in order, S0 to S7. Each is one PR of a few hundred lines at most,
tests included. S0 comes first because nothing can be tested until the harness
compiles. S1 and S2 come next because they are about crashes and safety. S6 comes
after S1–S5 because it changes the console output and the README, which the earlier
stages touch too.
