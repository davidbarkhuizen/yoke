# Workplan: resolving the code review of 2026-12-21

This plan fixes every finding in [`code-review-2026-12-21.md`](code-review-2026-12-21.md)
(“the review”): the blocker, findings 2–34, the duplicated-code items D1–D13 and the
dead code. It is written against `main` at `4982a2f`, the commit that added the review.

Finding numbers (1–34) and the review's duplicated-code IDs (D1–D13) are the review's.
This plan's own decisions are numbered **W1–W18**, its stages **S0–S8** and its open
questions **O1–O3**, so they don't clash with the review's IDs.

**Revised on 2026-12-21 after an independent review of this plan** by a second Claude
agent, which had read-only access to the code. It found seven errors (E1–E7), seven
gaps (G1–G7) and five possible improvements (I1–I5). This revision takes in all of
them; the second table under [Coverage](#coverage) says where. The biggest change:
finding 17 was only half right, and the first version of this plan "confirmed" it and
would have broken connection handling (E1). The revision also adds four decisions
(W15–W18), splits the old S6 in two, and so renumbers the old S7 as S8.

## Ground rules

- **One stage = one branch = one pull request**, squash-merged into `main` before the
  next stage branches from an up-to-date `main`. Stages are not stacked.
- **Every stage adds tests for what it fixes.** No fix counts as done without a test
  that would fail on the old code, except where a stage says why it can't have one.
- **The full suite must pass on every PR.** From S0 on, CI runs it (see the CI
  decision, W2).
- **No behaviour change beyond the findings** of the review and of the independent
  review of this plan. Features the specification lists but that were never built
  (finding 33) are recorded, not built (see W14).
- **Tests don't need a running Ollama server.** They use a fake client (W1). A live
  smoke test on jebel closes the plan (S8).

## What was checked while writing this plan

- `src/harness/tether.py` really fails to compile (`SyntaxError: with Barry as BDFL,
  use '<>' instead of '!='`). Findings 2, 3 and 7 were checked against the source.
- **Finding 17 is half right** (run against a closed port with `ollama` 0.6.5 and
  `httpx` 0.29.0):

  | Call | What it raises |
  | --- | --- |
  | `ps()`, `list()`, `chat(stream=False)` | the built-in `ConnectionError`; `_request_raw` (`ollama/_client.py:768-769`) converts it |
  | `chat(stream=True)`, which `tether.py` uses | a raw `httpx.ConnectError`, raised when the stream is read; the streaming path (`_client.py:806-820`) never goes through `_request_raw` |

  So today the `except httpx.ConnectError` in `tether.py:139` is the only handler
  that works for `?`, `dialog` and tasks, and `command_logic.py:13` handles the rest.
  Two handlers are still one too many; S5 merges them into one that catches both
  (E1).
- **For finding 16:** `AsyncClient.ps()` is public in `ollama` 0.6.5
  (`_client.py:1366`), so `ps` can use it.
- **For finding 15:** Ollama builds each tool's schema from `inspect.signature` and
  the `Args:` section of `inspect.getdoc`. Running `ollama._utils.convert_function_to_tool`
  on today's tools gives `divide`, `subtract` and `get_day_of_week` empty parameter
  descriptions.
- Ollama's tool message has no error field (relevant to W3).
- The repo has **no CI** and **no tests**. It is **public** on GitHub, so GitHub
  Actions minutes are free. The launcher is already mode `100755` in git; only its
  shebang is broken.
- **Ollama runs on jebel** (O1): version 0.40.25, reachable from the development
  machine at `jebel.local:11434`. The development machine itself has no Ollama.
- Local Python is 3.14.4; the README says 3.10+.

## Decisions

Decisions W1–W18 are settled here, with the alternatives weighed. Any of them can be
reopened before its stage starts.

### W1. Tests use a fake Ollama client

- **Chosen: a fake `AsyncClient`.** It sits in `tests/fakes.py` and replays scripted
  `ChatResponse` streams (content, thinking, tool calls, `done` with stats). It
  records every request. It fails the way the real client does (E1):
  - `chat(stream=True)` raises `httpx.ConnectError` when the stream is first read
  - `list()` and `ps()` raise `ConnectionError`
  - any call can be told to raise `ollama.ResponseError` (for example, model not
    found)
  - Pros: fast and deterministic; runs in CI; can produce the cases that are hard to
    get from a real model (a model asking for a tool that doesn't exist, endless tool
    calls, a mismatched model name).
  - Cons: it only fakes the client's behaviour. Changes in `ollama` itself are caught
    only by pinning the version (W10) and by the live smoke test (S8). Its failure
    modes were copied from `ollama` 0.6.5 and must be rechecked when the pin moves.
- Alternative: **tests against a live Ollama server.**
  - Pros: real behaviour.
  - Cons: slow; the results depend on the model; can't run in CI.
- Alternative: **mocking with `unittest.mock`.**
  - Pros: no extra file.
  - Cons: a stream of responses is awkward to describe with mocks, and mocks drift
    from the real types. The fake builds real `ollama` types (`ChatResponse`,
    `Message.ToolCall`).

### W2. CI on GitHub Actions from S0, on the oldest and newest Python

- **Chosen:** a workflow runs on every push and pull request, on Python 3.10 (the
  README's minimum) and 3.14. It installs the pinned requirements, runs
  `python -m compileall -q src`, checks the launcher (S0), and runs `pytest`.
  - Pros: catches the class of bug behind the blocker on every PR; free on a public
    repo; makes the merge gate mean something; proves the README's version claim
    (G6).
  - Cons: a small workflow file to maintain; merges wait for CI, a minute or two.
- Alternative: **3.14 only, and change the README to say 3.14.**
  - Pros: one job; the pins only need to work on one version.
  - Cons: drops supported versions without a reason.
- Alternative: **no CI; run the tests locally before each merge.**
  - Pros: nothing to maintain.
  - Cons: relies on memory. The blocker went unnoticed for six months for exactly
    this reason.
- If a pin can't install on 3.10, S0 raises the README's minimum to the lowest version
  that passes, and the matrix with it.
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

### W4. The tool-call loop is capped, and ends with a consistent history

- **Chosen:** a new setting, `harness.max_tool_rounds` in `yoke.config.json`
  (default 10). When the model still asks for tools after that many rounds:
  1. each pending tool call gets a tool message `error: tool round limit (N) reached`,
     so no call in the history is left unanswered (E5)
  2. one last request goes out with no tools, so the model answers from what it has
  3. that response is returned with `failed=True` and
     `failure_error="tool round limit (N) reached"`, the console says so, and the run
     is written to disk as usual
  - Pros: a guard against runaway loops, as the best-practice note recommends; the
    user still gets an answer; `dialog` carries a valid history into its next turn.
  - Cons: a legitimate long chain of tool calls hits the cap (the setting raises it);
    one extra request at the cap.
- Alternative: **stop at once and strip the unanswered `tool_calls`** from the last
  assistant message.
  - Pros: no extra request.
  - Cons: no answer for the user; the history no longer shows what the model asked
    for.
- Alternative: **a fixed constant.**
  - Pros: one less setting.
  - Cons: changing it means editing code.
- Alternative: **cap on total time.**
  - Pros: bounds wall-clock time.
  - Cons: depends on the machine and the model; rounds are the quantity that actually
    runs away.

### W5. Files the model writes outside `files/` are refused, not repaired

- **Chosen:** one function, `safe_child_path(root, relative) -> Path | None`, in
  `common/file_utils.py`. It refuses a path when:
  - it is absolute
  - it contains a NUL character
  - `(root / path).resolve()` is not inside `root.resolve()`
  - `(root / path).resolve()` *is* `root.resolve()` (for example `.`, `./`, `a/..`;
    E3)

  A refused file is reported (`refused: <path> (outside files/)`). Each file is
  written in its own `try`, so a write that fails (for example `a` and then `a/b`,
  where `a` is already a file) is reported the same way and the other files are still
  written (E3).
  - Pros: no guessing about intent; symlink escapes are caught by `resolve()`; one
    bad path can't cost the rest; easy to test.
  - Cons: a model that wrote `/src/app.py` meaning `src/app.py` loses that file.
    It's reported, so the user can see it.
- Alternative: **cleaning up the path** (dropping a leading `/` and any `..`).
  - Pros: keeps more files.
  - Cons: rewrites what the model asked for in ways nobody sees, and cleaning up
    paths is a classic source of escape bugs.

### W6. Fences: CommonMark lengths, plus nesting for what models write

Finding 10 has two halves. The harness's own round trip (render, then parse) is
fixed by fence lengths alone. Model output is not: the `write-code` prompt
(`system/task/write-code/system.md:94-100`) asks for a three-backtick outer fence,
so a three-backtick block inside a file still ends the file early under CommonMark
rules (E4). The owner chose to do both of the following (2026-12-21).

- **Chosen, part 1: fence lengths, as in CommonMark.**
  - The renderer opens each file block with one more backtick than the longest run
    of backticks in the content (at least three).
  - The parser records the opening fence's character (`` ` `` or `~`) and length; a
    fence of the same character that is shorter than the opening one is content.
  - The parser tracks every fenced block, marked or not, so a `**`path`**` line
    inside an unmarked block is not taken as a file (I4).
  - Line endings are kept as they are: lines are split on `\n` only and `\r` is no
    longer stripped from the content; the marker and fence patterns ignore a trailing
    `\r` (I4). A round trip is then exact for LF and CRLF content alike.
- **Chosen, part 2: the prompts ask for longer outer fences.**
  `write-code/system.md` and `find-and-fix-bugs/system.md` say that the outer fence of
  each file block must be longer than any fence inside it (four backticks when the
  file contains three-backtick blocks), and that every inner opening fence carries a
  language name. The example in each prompt shows it.
- **Chosen, part 3: a nesting heuristic for model output that ignores part 2.**
  Inside a marked file block opened with a fence of character *c* and length *n*:
  - a line that is a fence of *c*, at least *n* long, **with** a language name
    (```` ```python ````) opens a nested level
  - a bare fence of *c*, at least *n* long, closes the innermost open level
  - the file ends when the outer level closes
  - if the output ends with levels still open, the file keeps everything up to the
    end and is reported as `unterminated: <path>`

  When the model follows part 2, inner fences are shorter than the outer one and the
  heuristic never comes into play.
  - Pros: the prompt makes the clean case the common one; the heuristic rescues the
    output models write today, including runs made with the old prompts.
  - Cons: two mechanisms to test. The heuristic guesses wrong when a file contains a
    bare fence that *opens* a block (no language name): that fence closes the file
    early. Part 2 asks for language names to make this rare.
- Alternative: **only the prompt change.**
  - Pros: standard markdown; no heuristics.
  - Cons: models don't always follow it, and output from older prompts stays broken.
- Alternative: **only the heuristic.**
  - Pros: works on any output.
  - Cons: every file depends on a guess, even when the model could have been told.
- Alternative: **a markdown library** (for example `markdown-it-py`).
  - Pros: complete CommonMark.
  - Cons: a new dependency; CommonMark itself truncates the model's output here, so
    the heuristic would still be needed.

### W7. Run folders: one format, and never reused

- **Chosen:** one helper, `new_run_folder(root: Path, now: datetime | None = None) -> Path`,
  in a new module `harness/run_folder.py`. `now` lets tests fix the clock (G7). It
  creates `root/YYYYMMDD/HHMMSS` with `mkdir(parents=True, exist_ok=False)`. If that
  folder exists it tries `HHMMSS-02`, `HHMMSS-03`, and so on up to `-99`, then raises.
  The suffix has two digits so the folders sort in order (I5). Tasks, queries and
  dialogs all use it. The dialog writes under `user/dialog/` instead of `user/query/`;
  it currently borrows the query folder, which the review didn't list.
  `user/dialog/**` is added to `.gitignore`.
  - Pros: fixes findings 12 and 23 and duplicated-code item D2 together; folders
    sort by time; creating the folder is atomic, so two runs can't share one.
  - Cons: the task folder changes from `generated/20261221_101500` to
    `generated/20261221/101500`. Old run folders stay where they are.
- Alternative: **add microseconds to the name.**
  - Pros: unique in practice.
  - Cons: still not guaranteed; worse to read.

### W8. Raw model responses are logged under `log.root_folder`

- **Chosen:** a small module, `harness/raw_log.py`, configured once at startup with
  `config.log.root_folder`. `tether.prompt` calls `raw_log.write(model, round,
  chat_responses)` in its `finally`, so every request is logged, every tool round
  included (G4), and failed requests too. Each entry starts with a header line (time,
  model, tool round). Entries go to `<log.root_folder>/YYYYMMDD.log`, the date taken
  at write time, so a session that runs past midnight moves to the next file. The
  folder is created when needed. `*.log` is already in `.gitignore`.
  - Pros: uses the existing setting (finding 20); nothing has to be threaded through
    `RawPromptRequest`, so follow-up rounds can't lose it; a separate file per day
    with a separator per request.
  - Cons: module state set at startup (tests configure it per test); the raw log is
    not next to each run's output; the header can't name the command, which `prompt`
    doesn't know.
- Alternative: **a `log_path` field on `RawPromptRequest`** (the first version of
  this plan).
  - Pros: no module state.
  - Cons: `prompt_and_handle_tool_calls` builds a new request for each round
    (`tether.py:189`), so the field is lost after the first round unless every
    construction site carries it.
- Alternative: **Python's `logging` with a file handler.**
  - Pros: standard; levels and handlers for free.
  - Cons: a day-named file needs a custom handler or a rotating one that names files
    differently; more setup for one raw stream.
- Alternative: **a `raw.log` in each run folder, and remove the setting.**
  - Pros: each run holds everything about itself.
  - Cons: `prompt()` would need the run folder before the run exists, and
    `call-tool` has no run folder; the setting would be deleted rather than fixed.

### W9. `call-tool` reads its arguments as JSON, from the raw line

- **Chosen:** `json.loads` on the rest of the line after the tool name, exactly as
  typed. Commands receive the text after the command name unchanged (W15), so
  whitespace inside JSON strings survives (G5). No arguments means `{}`. The result
  must be a JSON object, or the command prints the usage line with an example:
  `call-tool divide {"dividend": 1, "divisor": 4}`.
  - Pros: matches what models send (the best-practice note: "always parse tool input
    as JSON"); no code runs; `true`/`false`/`null` work, which fixes the
    `True` → `true` crash once input is no longer lowercased.
  - Cons: Python spellings (`{'a': 1}`, `True`) no longer work.
- Alternative: **`ast.literal_eval`.**
  - Pros: accepts Python dictionary literals, so current habits keep working.
  - Cons: rejects `true`/`null`; a second syntax to document; diverges from the
    model's path.

### W10. Dependencies pinned exactly, from one fresh install

- **Chosen:** in S0, install into a fresh `.venv` and pin each top-level package in
  `requirements.txt` and `requirements.dev.txt` with `==` (taking the versions from
  `pip freeze`), choosing versions that install on both CI Pythons (W2). Transitive
  dependencies stay unpinned. `tabulate` is removed: nothing imports it (G6).
  `typing_extensions` imports are replaced with `typing` and `collections.abc`
  (`Callable`, `Sequence`; I5) rather than added as a dependency.
  - Pros: findings 16 and 17 can't silently come back with a new `ollama` release;
    CI and local runs install the same versions; simple.
  - Cons: upgrades are manual (one PR that bumps a version, rechecks the fake's
    failure modes (W1), and runs the suite).
- Alternative: **a full lock file** (pip-tools or uv).
  - Pros: fully reproducible.
  - Cons: a new tool and workflow for a small project.
- Alternative: **minimum versions only** (`>=`).
  - Pros: picks up fixes automatically.
  - Cons: an `ollama` release can break the harness between two runs of CI.

### W11. The launcher is run as `./yoke`

- **Chosen:** S0 fixes the shebang to `#!/usr/bin/env bash`; the file is already
  executable in git (E2). The launcher is then run as `./yoke [command]`. Each
  command runs in its own process, so its functions and variables can't leak into the
  user's shell, and the function named `test` can no longer hide the shell's
  built-in. In S7 the functions get a `yoke_` prefix anyway, the usage text names
  `yoke` and lists only real commands, and `clean` removes `__pycache__` folders and
  `.pytest_cache` without `sudo` (subject to O3). S3 fixes how the launcher passes
  arguments: today `shift 1` drops the first argument before the default case starts
  the harness, so `./yoke --config x` would lose `--config` (W17).
  - Pros: fixes every point under finding 21; no behaviour depends on sourcing.
  - Cons: the README examples change from `. yoke` to `./yoke`.
- Alternative: **keep it sourced and only rename things.**
  - Pros: smallest change.
  - Cons: anything that is defined still leaks into the user's shell.

### W12. One source of defaults, with a test that keeps the shipped config in step

- **Chosen:** the defaults live only in `src/config.py`. `yoke.config.json` stays in
  the repo; commit #3 deliberately ships it. A test asserts that it equals
  `asdict(YokeConfig())`. The README stops repeating the defaults and points to
  `config.py` and the shipped file. The default model is `qwen3.6:35b-a3b` (O2).
  Machines that need other settings use their own file through W17, so the shipped
  file never has to be edited locally.
  - Pros: fixes finding 19 and D4; drift fails CI instead of surprising a user.
  - Cons: changing a default means editing two files, but the test says so.
- Alternative: **stop shipping `yoke.config.json`** (generate it on first run and
  ignore it in git).
  - Pros: one source with no test needed.
  - Cons: undoes a deliberate choice (#3); new users lose a file they can read and
    edit before the first run.

### W13. Tool schemas are checked by a test, through Ollama's own converter

- **Chosen:** fix the three docstrings and the "as a float" `Returns:` lines by hand
  (the tools return strings). Add a test that runs
  `ollama._utils.convert_function_to_tool` on every registered tool, which is what
  the model actually receives (I1), and asserts that the tool and each of its
  parameters have a non-empty description, that every parameter is annotated, and
  that every tool function is a coroutine function, since `call_tool` awaits it. The
  maths tools stay as separate files.
  - Pros: fixes finding 15 and the drift behind D9; tests the schema itself rather
    than a copy of Ollama's parsing; protects every future tool.
  - Cons: `_utils` is private; the pin (W10) holds it still, and a bump that moves it
    fails loudly in this one test. The maths files still look alike.
- Alternative: **compare the docstring's `Args:` names with the signature ourselves.**
  - Pros: no private import.
  - Cons: re-implements Ollama's parsing, and can pass while the schema is still
    wrong.
- Alternative: **a factory that builds the binary maths operations.**
  - Pros: removes the copies.
  - Cons: Ollama builds the schema from `__name__`, the signature and `__doc__`, so a
    factory must set all three by hand, which is fragile; it would also protect only
    the maths tools.

### W14. Unbuilt items in the specification are recorded, not built

- **Chosen:** in S8, `docs/SPECIFICATION.md` gets a status line under each
  objective (built, not built, partly built), as finding 33 describes. Building them
  is feature work for a later plan.
  - Pros: keeps this plan to fixes; the specification stops implying they exist.
  - Cons: the features stay missing.
- Alternative: **build them here.**
  - Pros: closes finding 33 completely.
  - Cons: three features (request settings, semantic context types, cancelling
    mid-response) would land inside a cleanup, with their own design questions.

### W15. Commands receive the rest of the line as typed

- **Chosen:** `runloop` splits off the command name (the first word, lowercased for
  matching) and passes the rest of the line, unchanged, to
  `execute(model, args_text: str)`. Commands that want words call a shared
  `split_args(args_text)`; `?` sends the text as typed; `call-tool` parses JSON from
  it (W9).
  - Pros: fixes finding 2 at its root; no whitespace lost inside queries or JSON
    (G5); one place decides how arguments are split.
  - Cons: every command's `execute` signature changes (S3 touches them all anyway,
    for D7 and D8).
- Alternative: **keep `args: list[str]` and add `raw: str` beside it.**
  - Pros: smaller diff.
  - Cons: two versions of the same input for every command to choose between.

### W16. Ctrl-C clears the line at the prompt and cancels the command while one runs

- **Chosen:**
  - **At a prompt** (the harness's or `dialog`'s), Ctrl-C clears the line and shows
    the prompt again, as a shell does. Python's default SIGINT handler is in place
    while `input()` waits, so `input()` raises `KeyboardInterrupt`, which the prompt
    catches.
  - **While a command runs**, each command runs as its own `asyncio` task, and
    `loop.add_signal_handler(SIGINT, task.cancel)` is in place until it ends. Ctrl-C
    cancels that command only; `execute_harness_command` reports `cancelled` and the
    prompt returns. A cancelled request is still written to the raw log (W8).
  - Ctrl-D (`EOFError`) ends the harness at its prompt, and ends the dialog (back to
    the harness prompt) inside `dialog` (G2).
  - `exit`, `quit` and Ctrl-D are the ways out.
  - Pros: fixes the failure the independent review reproduced (G2): today the first
    Ctrl-C at the prompt does nothing visible, and the next command is silently
    cancelled. Matches what people expect from a shell and from other model
    command-line tools.
  - Cons: switching signal handlers between the prompt and a command is subtle and
    needs care; the tests can inject `KeyboardInterrupt`, `EOFError` and a cancelled
    task, but the real terminal behaviour is checked only by hand (S3, S8).
- Alternative: **Ctrl-C at the prompt exits.**
  - Pros: simplest.
  - Cons: easy to lose a session by pressing it once too often while a response
    streams.
- This is the "cancelling mid-response" item of the specification (objective 4) in
  its plainest form. The specification's richer version stays for later (W14).

### W17. A config file can be named on the command line

- **Chosen:** `entrypoint.py` takes `--config PATH` (with `argparse`); without it,
  `./yoke.config.json` is used as now. The smoke test runs with a local, uncommitted
  file that names jebel (G1).
  - Pros: explicit; shows up in `--help`; the shipped file stays equal to the
    defaults (W12).
  - Cons: the launcher must pass its arguments through (W11's argument fix).
- Alternative: **an environment variable, `YOKE_CONFIG`.**
  - Pros: no launcher change.
  - Cons: invisible; easy to leave set by mistake.

### W18. Which input files the model sees, and under which names

- **Chosen:** in `load_user_prompt_for_task_from_disk`:
  - every regular file under `files/` is included, found with `Path.rglob("*")`
    (which, unlike `glob`, includes dotfiles such as `.gitignore`), except anything
    inside a `.git` folder (G3a)
  - files are named relative to `files/` (`src/x.py`, not
    `user/task/<spec>/files/src/x.py`), which is what the `write-code` prompt asks
    the model to use (G3b)
  - a file that is binary or not valid UTF-8 is skipped, and every skipped file is
    named on the console (finding 34, G3c); today an invalid UTF-8 file ends the task
  - the paths are sorted, so the prompt is the same from run to run (finding 11)
  - Pros: the model sees the files the user put there, under the names it should
    write back; no file can end the task.
  - Cons: dotfiles such as `.env` now reach the model. It is a local model, and the
    user chose what to put in `files/`, but the README will say so.
- Alternative: **skip dotfiles.**
  - Pros: secrets in `.env` never reach the model.
  - Cons: misses files that matter for code (`.gitignore`, `.editorconfig`), and
    hides them silently unless listed.

## Open questions

- **O1. Which Ollama server and model should the live smoke test (S8) use?**
  **Answered 2026-12-21: jebel.** It is back in service with its CPU package power
  limits held at 65/65 W (PL1/PL2) from every boot. Ollama 0.40.25 runs there,
  listening on the network (`OLLAMA_HOST=0.0.0.0:11434`) with one model loaded at a
  time (`OLLAMA_MAX_LOADED_MODELS=1`). The smoke test reaches it through a local
  config file named with `--config` (W17). Before the test, check that both limits
  read 65 W and that jebel has enough free memory for the model.
- **O2. Which model is the default?** **Answered 2026-12-21: `qwen3.6:35b-a3b`**
  (24 GB; fits jebel's 30 GB). `config.py` and the README already name it; S7 makes
  the shipped `yoke.config.json` match. `qwen4:35b-a3b` is set aside for now: its
  smallest official build is 37 GB, more than jebel's memory.
- **O3. What should `./yoke clean` do?** It currently runs `sudo find . -exec touch {} +`,
  which resets timestamps rather than cleaning. If that was deliberate (for example to
  fix clock skew after copying the tree), it should get its own honest name. If not
  answered, S7 makes `clean` remove caches and drops the `touch`.

## Stages

Each stage below gives the findings it closes, the changes file by file, the tests it
adds, and when it counts as done.

### S0 — Get it running, and make sure it stays running

Closes: **1**, **30** (the scaffold; every later stage adds tests), **32**, **25**,
the shebang under **21**.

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
4. `requirements.txt`, `requirements.dev.txt`: pin the versions (W10); remove
   `tabulate`. Replace `typing_extensions` with `typing` and `collections.abc` in
   `model.py`, `yoke.py` and `help.py`.
5. Launcher:
   - the shebang becomes `#!/usr/bin/env bash` (E2); the file mode is already right
   - the `test` function runs `python -m pytest` from the repo root (`cd src` is no
     longer needed)
   - the rest of the launcher waits for S3 (argument passing) and S7
6. `.github/workflows/test.yml` (W2): on push and pull request, on Python 3.10 and
   3.14:
   - install both requirements files
   - run `python -m compileall -q src`
   - check that the launcher's first line is `#!/usr/bin/env bash` and that
     `./yoke help` exits with code 0 (G7: `bash -n` would pass on today's broken
     launcher too)
   - run `python -m pytest`
7. `pyrightconfig.json`: ignore `user/task/**/files` instead of the old
   `user/specifications/**/files` (finding 25).

Done when:
- CI passes on the PR, on both Pythons
- with the deleted line put back, the import test fails (check once by hand and
  record it in the PR description)
- `./yoke` starts and prints the help table; the live connection is checked in S8

### S1 — The tool-calling loop never crashes, and never hides an error

Closes: **3**, **4**, **5**, **6**, **8**, **28**, **29**, D3, D5; starts **26** and D10.

Changes:

1. `src/markdown/display.py`: add `display_error(console, message)`, which prints
   `error: <message>`, so S1–S5 write no new hand-made error strings (I3). S6 moves
   the old ones over.
2. `src/harness/tool/tool_logic.py`:
   - `call_tool` returns a `ToolResult` (W3)
   - an unknown tool name returns `error: no tool named X; available: ...` instead of
     indexing an empty list
   - arguments that don't fit the function's signature (wrong or missing names,
     caught with `inspect.signature(...).bind`) return an error result before the call
   - an exception from the tool returns `error: <tool> failed: <type>: <message>`
     and still prints the traceback to the console
3. `src/harness/tether.py`:
   - `prompt_and_handle_tool_calls` sends `result.text`, never `str(None)` (finding 4)
   - cap the rounds as W4 describes: add a `HarnessConfig` with
     `max_tool_rounds: int = 10` to `YokeConfig`, and pass it in from the commands
     (they already hold `config`)
   - line 148: change the condition to `len(rsp_content_text) != 0` (finding 6)
   - build `system_message` only when there is a system prompt (finding 28)
   - drop the separate `tools` parameter and use `rq.tools` everywhere, so the first
     request and the follow-up requests send the same tools (D3); update the three
     callers
4. `src/harness/tool/tool_registry.py`:
   - `load_tools` raises `ValueError` naming any tool name that appears twice
     (finding 29)
   - delete `tools_for_tag` (D5)
5. `src/harness/command/commands/call_tool.py` (finding 8):
   - parse the arguments as JSON (W9); no arguments means `{}`. Until S3 changes how
     commands receive their arguments (W15), it joins the words it is given.
   - with no tool name, print the usage line
   - return `not result.is_error`
   - remove the five unused imports (part of the dead-code list)

Tests (`tests/test_tool_logic.py`, `tests/test_tether.py`, `tests/test_call_tool.py`):

- an unknown tool name gives an error result and the run continues
- `divide` with divisor 0 gives an error result whose text names `ZeroDivisionError`
- wrong argument names give an error result, and the tool function is not called
- the fake client asks for a tool every round:
  - the loop stops after `max_tool_rounds` rounds
  - every tool call in the history has an answering tool message
  - the last request carried no tools
  - the response has `failed=True`
- a capped `dialog` turn followed by a second turn sends a history in which every
  assistant `tool_calls` entry is answered (E5)
- the model receives the error text in a tool message: check the fake client's
  recorded messages
- `call-tool get_current_date_time` with no arguments succeeds
- `call-tool divide {"dividend": 1, "divisor": 0}` returns `False`
- `call-tool x {not json}` prints the usage line and doesn't raise
- `call-tool x {"flag": true}` passes `True` to the tool. The test registers a fake
  tool by patching `harness.command.commands.call_tool.load_tools` (G7).
- two tools with the same name make `load_tools` raise
- the follow-up requests are sent the same tools as the first request

Done when: the tests above pass, and no path from a model's tool call to
`call_tool` can raise past `prompt_and_handle_tool_calls`.

### S2 — Files in and out of the model are complete and stay in their folder

Closes: **9**, **10**, **11**, **34**, D6, D13, the docstring in finding 27.

Changes:

1. `src/common/file_utils.py`: add `safe_child_path(root, relative)` (W5).
2. `src/harness/task/task_logic.py`, `write_prompt_response_elements_to_disk`:
   - write each extracted file through `safe_child_path`, each in its own `try` (W5)
   - report every refused or failed path, and every file reported `unterminated`
     (W6); the return value lists what was not written
3. `src/markdown/parse.py` (W6, parts 1 and 3):
   - fences: character and length recorded; shorter fences are content; `~~~`
     accepted
   - every fenced block tracked, marked or not
   - the nesting heuristic inside marked blocks
   - lines split on `\n` only; `\r` kept in the content
   - the docstring says the function returns `TextFile` objects (finding 27, second
     point)
4. `src/markdown/render.py`, `markdown_file_block_for_text_file`: open with a fence
   longer than any run of backticks in the content (W6, part 1).
5. `system/task/write-code/system.md` and `system/task/find-and-fix-bugs/system.md`
   (W6, part 2): ask for an outer fence longer than any fence in the file and a
   language name on every inner opening fence; show it in the example.
6. `task_logic.py`, `load_user_prompt_for_task_from_disk` (finding 11, finding 34,
   W18):
   - `Path.rglob("*")` under `files/`, regular files only, nothing inside `.git`,
     sorted
   - paths relative to `files/`
   - binary and non-UTF-8 files skipped and named on the console
7. `task_logic.py`, `load_system_prompt_for_task_from_disk`: drop the
   `os.path.exists` pre-check and keep only the `try`/`except` (D6).
8. `task_logic.py`, `context_file_block_for_text_files`:
   `"\n".join(markdown_file_block_for_text_file(f) for f in text_files)` (D13).

Tests (`tests/test_markdown_files.py`, `tests/test_task_files.py`):

- these paths are all refused and nothing is written outside `tmp_path`:
  - `../x`, `../../etc/x`, `a/../../x`
  - `/tmp/evil`
  - a symlink inside `files/` pointing outside
  - a path containing a NUL
  - `.`, `./` and `a/..` (E3)
- `a/b/c.py` is written
- extracted files `a` then `a/b`: `a/b` is reported as failed, and a third file after
  it is still written (E3)
- round trip: render → parse gives back exactly the original files, for content with
  ``` blocks, with ```` blocks, with `~~~` blocks, with CRLF line endings, and with a
  trailing newline
- the review's exact counterexample (`intro\n```python\nx=1\n```\nafter`) comes back
  whole through the renderer
- **model-style output** (E4): a three-backtick outer fence around a file holding a
  ```` ```python ```` … ```` ``` ```` block, followed by more text and a second file.
  Both files come back whole.
- an unclosed outer block keeps its content and is reported `unterminated`
- a `**`path`**` line and fence inside an unmarked fenced block are not extracted
- input files:
  - `Makefile`, `LICENSE`, `.gitignore` and `dir/Dockerfile` are picked up
  - nothing under `.git/` is picked up
  - paths are relative to `files/`, and the order is sorted and stable
  - a binary file and a Latin-1 file are skipped and named, and the task continues

Done when: the tests above pass, and a task run against the fake client, whose output
holds a markdown file containing a code block in the old three-backtick style,
extracts the complete file.

### S3 — Input reaches the commands unchanged, and commands check their arguments

Closes: **2**, **18**, **31**, D7, D8; the argument passing under **21**.

Changes:

1. `src/harness/yoke.py`, `runloop` (finding 2, W15):
   - strip the line, split off the first word, lowercase only that word for matching
     (`exit` and `quit` included), and pass the rest of the line unchanged
   - remove the `try`/`except` around `split` and the `case []` branch (dead code)
2. Every command's `execute` takes `args_text: str` (W15); a shared `split_args`
   splits it into words where a command needs that. `call-tool` parses its JSON from
   the raw text (W9).
3. Ctrl-C and Ctrl-D (finding 18, second point; W16):
   - at the harness prompt: Ctrl-C clears the line, Ctrl-D exits
   - in `dialog`: Ctrl-C clears the line, Ctrl-D ends the dialog
   - each command runs as a task that Ctrl-C cancels; `execute_harness_command`
     reports `cancelled`
   - `yoke()` keeps its `finally: await client.close()` but no longer prints the
     traceback and re-raises; `entrypoint.py` prints a single traceback for anything
     unexpected and exits with code 1
4. `src/config.py` and `entrypoint.py` (finding 18, first point; W17):
   - catch `json.JSONDecodeError` and `dacite` errors, print
     `<path> is invalid: <reason>` and exit with code 2; a missing default file still
     creates the defaults
   - `--config PATH` names another file; a missing named file is an error, not a
     reason to create one
5. Launcher (W11): the default case passes every original argument to the harness;
   today `shift 1` drops the first.
6. Arguments (finding 31):
   - `?` with no text prints its usage line
   - `use-model X` checks `X` against `client.list()`. It accepts `X` when the list
     holds `X` or `X:latest` (E7). An unknown name prints the available models and
     keeps the current one.
   - if the server can't be reached, `use-model` refuses to switch and says so
   - `switch_model` loses its constant `True` return value
   - `list-models`, `list-tasks`, `list-tools`, `ps` and `help` print their usage line
     when given arguments
7. Names and usage strings:
   - remove the `name` property, which is never read, from `abstract.py` and the four
     commands that override it (D7)
   - every `usage` string starts with `self.command` (D8)

Tests (`tests/test_runloop.py`, `tests/test_config.py`, `tests/test_commands.py`):

- `? What  Is X` reaches the command as `What  Is X`, both spaces kept
- `USE-MODEL Foo` matches `use-model` and passes `Foo` through unchanged
- `call-tool x {"s": "a  b"}` passes `"a  b"` with both spaces (G5)
- `EOFError` from `input` ends the loop cleanly; inside `dialog` it returns to the
  harness prompt (G2). The tests patch `builtins.input` (G7).
- `KeyboardInterrupt` from `input` gives a fresh prompt, and the next command runs
- a command task cancelled mid-request reports `cancelled`, and the next command runs
- invalid JSON in the config exits with code 2 and prints one line, no traceback
- `--config other.json` loads that file; a missing named file exits with an error
- the launcher passes `--config x` through: run `./yoke --config x` with the
  entrypoint replaced by a stub that prints its arguments
- `?` alone prints the usage line and makes no request to the fake client
- `use-model nope` keeps the old model; `use-model foo` is accepted when the list
  holds `foo:latest`
- each listing command, given an argument, prints its usage line

Done when: the tests above pass; no command raises past `execute_harness_command`
for any input a user can type; and Ctrl-C at the prompt and during a streamed
response has been tried by hand in a real terminal, recorded in the PR.

### S4 — Every run gets its own folder, and the log goes where the config says

Closes: **12**, **20**, **23**, D2.

Changes:

1. New `src/harness/run_folder.py` with `new_run_folder(root, now=None)` (W7).
2. `task_logic.py:202`, `query.py:32-37`, `dialog.py:44-49`: call it.
   - tasks: `user/task/<spec>/generated/`
   - queries: `user/query/`
   - dialogs: `user/dialog/`
3. One function writes a run's results: `write_prompt_response_elements_to_disk`,
   renamed `save_run(console, rsp, root) -> Path`. It creates the folder, writes the
   files, and returns the folder, which the command prints (D2).
4. Raw log (W8): new `src/harness/raw_log.py`, configured in `harness_llm` from
   `config.log.root_folder`; `tether.prompt` writes to it in its `finally`, with the
   tool round number. Remove the hard-coded `log.log`.
5. `.gitignore`: add `user/dialog/**`.

Tests (`tests/test_run_folder.py`, `tests/test_logging.py`):

- with `now` fixed, ten calls to `new_run_folder` give ten different folders,
  `HHMMSS`, then `HHMMSS-02` to `HHMMSS-10`, which sort in that order
- query, dialog and task runs all produce `<root>/YYYYMMDD/HHMMSS[-nn]/output.md`
  (fake client, temporary directory; `builtins.input` patched for `dialog`)
- a query with two tool rounds writes three entries to
  `<log.root_folder>/YYYYMMDD.log`, each under its own header line (G4)
- a request whose stream fails is still logged
- no `log.log` appears in the working directory

Done when: the tests above pass.

### S5 — Talking to Ollama through its public API, with consistent numbers

Closes: **7**, **13**, **16**, **17**, **22**, D1, D11.

Changes:

1. `src/harness/command/commands/ps.py`: `await self.client.ps()` (finding 16).
2. Connection and server errors (finding 17, E1), handled in one place,
   `command_logic.execute_harness_command`:
   - `ConnectionError` and `httpx.ConnectError`: `cannot reach ollama at host:port`
   - other `httpx.TransportError`s (a read timeout, a server that dies mid-stream):
     `lost connection to ollama at host:port: <reason>`
   - `ollama.ResponseError`: `ollama: <error> (status <code>)`, for example a model
     that isn't there
   - each through `display_error`, and the command returns `False`
   - the `except httpx.ConnectError` in `tether.py` goes; its `finally` still writes
     the raw log (W8), so a failed request is logged and the error then reaches the
     one handler
3. `src/model/model.py`:
   - `tokens_in_per_second` returns `0`, not `9` (finding 7)
   - `load_duration_ms` becomes `load_duration_s`, divided by `1e9` (finding 22); the
     `stats.json` key changes, which the PR notes
4. `tether.py` (D11): move `safe_get` and `safe_divide` to module level, as one
   function `prompt_stats_from_chat_response(model, chat_response) -> PromptStats`
   - `None` and missing fields count as 0 throughout
   - `done_reason` is read with `.get`
5. Model tables (D1, finding 13): new `src/harness/command/model_table.py` with
   `model_table(models, exclude, key_map, alignment, size_fields) -> str`;
   `list-models` and `ps` both call it.
   - sizes are shown to one decimal place in decimal units, labelled to match: GB
     from 1 GB up, MB below (I2). Check the figures against `ollama list` and
     `ollama ps` on jebel, and note the result in the PR.
   - `ps`'s `size_vram` is converted the same way (E6)
   - a missing `size` or `details` (both optional in `ollama` 0.6.5) shows as empty,
     instead of raising (E6)
   - the differing key maps and alignments become arguments, so each command's
     current look is kept on purpose rather than by accident

Tests (`tests/test_stats.py`, `tests/test_model_table.py`, `tests/test_connection.py`):

- a zero `prompt_eval_duration` gives 0 tokens per second
- `load_duration_s` is in seconds
- a final chunk without `done_reason` doesn't raise
- `model_table` directly (E6):
  - a 600,000,000-byte model shows `600.0 MB`; a 4,700,000,000-byte one shows
    `4.7 GB`
  - `size_vram` is converted
  - a model with no `size` or `details` gives a row, not an exception
  - `list-models`'s arguments and `ps`'s arguments each give their expected header
- the fake's streaming chat raises `httpx.ConnectError` (E1). The console shows
  `cannot reach ollama at …` once, with no stack trace, the command returns `False`,
  and the raw log still records the request.
- the fake's `list()` raises `ConnectionError`: the same message
- the fake raises `httpx.ReadTimeout` mid-stream: the `lost connection` message
- the fake raises `ResponseError("model not found", 404)`: the `ollama:` message
- `ps` calls `client.ps()` (the fake records it)

Done when: the tests above pass, and `grep -rn "_request" src` finds nothing.

### S6 — One look, and tool schemas the model can use

Closes: **14**, **15**, **26**, D9, D10, D12.

Changes:

1. `src/markdown/render.py`, `dict_list_to_markdown_table` (finding 14): escape `|`
   as `\|` and turn newlines into spaces in every cell; headers get the same
   treatment.
2. Tool docstrings (finding 15, D9, W13):
   - fix the `Args:` in `subtract`, `divide` and `get_day_of_week`
   - change "as a float" to "as a string" in the `Returns:` lines that say float
     (`divide`'s does not; I5)
   - `search_internet` (finding 26): drop the two `print`s and return
     `json.dumps(response)`
3. One way to show things (finding 26, D10, D12):
   - move every hand-made error string to `display_error` (added in S1); every error
     reads `error: <message>`
   - add `display_rule(console, char="-")`, and make the separator strings constants
     in `markdown/display.py`
   - streamed model output keeps using `print`, because it has to appear token by
     token; everything else goes through the console

Tests (`tests/test_render.py`, `tests/test_tool_schemas.py`, `tests/test_display.py`):

- `[{"a": "x|y"}]` renders one cell whose text is `x|y`; check by counting
  unescaped `|`
- the schema test of W13, run on every registered tool
- `search_internet`'s return value parses as JSON (with the HTTP call faked)
- no call to `display_text_as_markdown` or `print` in `src/` is passed a string that
  starts with `error` (found by walking the sources with `ast`), so new hand-made
  error displays fail CI. Error *results* sent to the model (W3) are not displays
  and are not affected.

Done when: the tests above pass.

### S7 — One set of defaults, an honest launcher, a README that matches

Closes: **19**, **21** (the rest), **24**, D4.

Changes:

1. Defaults (finding 19, D4, W12):
   - `config.py` is the one source of defaults, with `qwen3.6:35b-a3b` as the default
     model (O2)
   - `yoke.config.json` is made equal to `asdict(YokeConfig())`, including the
     `harness` section from S1
   - in `config.py`, plain defaults replace `field(default_factory=lambda: "...")`
     for strings and integers, and `Config(cast=[Enum])` goes (dead code)
2. Launcher (finding 21, W11, O3):
   - functions named `yoke_*`
   - the usage text says `./yoke [ arp-scan | clean | help | install | test ]`, and
     with no command (or with options such as `--config`) it runs the harness
   - `clean` as O3 decides
3. README (finding 24 and the rest):
   - `./yoke` in the examples, and `--config`
   - which tools each mode gets: `?` all of them, `dialog` the `LLM` and `TEMPORAL`
     tools, tasks none
   - which input files a task sends, under which names, and that dotfiles are
     included (W18)
   - how to ask for file blocks with longer outer fences (W6)
   - the run-folder layout and the log file
   - Ctrl-C and Ctrl-D (W16)
   - the `harness.max_tool_rounds` setting
   - "Configure" points to `config.py` and the shipped file instead of repeating the
     defaults
   - the supported Python versions, as CI proves them (W2)
   - the test command

Tests (`tests/test_config.py`, `tests/test_launcher.py`):

- the shipped `yoke.config.json` equals `asdict(YokeConfig())` (W12)
- `./yoke help` prints `./yoke [ arp-scan | clean | help | install | test ]`
- after `./yoke help` in a fresh `bash`, `type test` still reports the shell builtin
  (the launcher's functions don't leak)

Done when: the tests above pass, and the README examples match the code.

### S8 — Dead code, the last loose ends, and a closing check

Closes: **27** (first point), **33**, the dead-code list; then the live check.

Changes:

1. Dead code, as listed in the review:
   - delete `OllamaModel`, `display_markdown`, `write_lines_to_text_file_async` and
     `ListToolsCommand.__init__`
   - any of these that earlier stages already removed are crossed off, not done twice
2. `ChatRole.ASSISTENT` becomes `ChatRole.ASSISTANT`, everywhere it is used (finding 27).
3. `docs/SPECIFICATION.md`: a status line under each objective (W14).
4. A closing check: go through the review's findings 1–34 and D1–D13, and this plan's
   E1–E7, G1–G7 and I1–I5, and record next to each, in the coverage tables, the PR
   that closed it and the test that covers it.
5. Live smoke test on jebel (O1) with `qwen3.6:35b-a3b` (O2), through
   `./yoke --config <local file>`:
   - before starting, check that jebel's limits read 65/65 W and that it has room
     for the model
   - run `list-models`, `ps`, `? what day of the week is it?` (the model uses a tool),
     `call-tool divide {"dividend": 1, "divisor": 0}`, and one task
     (`! summarise-code yoke`)
   - press Ctrl-C during a streamed response, and once at the prompt
   - stop Ollama on jebel (or point the config at a closed port) and run `?`: one
     `cannot reach ollama` line, no stack trace
   - check the run folders, the log file and the extracted files
   - record the transcript in the PR

Done when: the coverage tables are complete, and the live smoke test passes.

## Coverage

Every item in the review, the stage and PR that closed it, and what covers it
(closing check, S8). Test names are in `tests/`; "by hand" items were checked
once and recorded in the PR.

| Item | Short label | Stage | PR | Covered by |
| --- | --- | --- | --- | --- |
| 1 | `tether.py` does not compile | S0 | #10 | `test_import.py` (fails with the line put back; #10); CI `compileall` |
| 2 | all input lowercased | S3 | #13 | `test_runloop.py::test_query_text_reaches_the_model_unchanged`, `::test_command_name_is_matched_case_blind_and_its_argument_kept` |
| 3 | unknown tool name crashes | S1 | #11 | `test_tool_logic.py::test_unknown_tool_gives_error_result` |
| 4 | tool failures sent as `"None"` | S1 | #11 | `test_tether.py::test_model_receives_tool_errors_as_text` |
| 5 | unbounded tool-call loop | S1 | #11 | `test_tether.py::test_loop_stops_at_the_cap_with_consistent_history` |
| 6 | condition always true | S1 | #11 | `test_tether.py::test_no_closing_rule_without_content` (added in S8) |
| 7 | 9 instead of 0 | S5 | #15 | `test_stats.py::test_zero_prompt_eval_duration_gives_zero_tokens_per_second` |
| 8 | `call-tool` problems | S1, S3 | #11, #13 | `test_call_tool.py` (the result or error shown once: S8); `test_runloop.py::test_call_tool_json_keeps_inner_whitespace` |
| 9 | model writes files anywhere | S2 | #12 | `test_task_files.py::test_unsafe_paths_are_refused`, `::test_symlink_out_of_the_folder_is_refused`, `::test_refused_paths_write_nothing_outside` |
| 10 | extracted files cut short | S2 | #12 | `test_markdown_files.py` (round trips, the review's counterexample, model-style nesting) |
| 11 | extensionless input files skipped | S2 | #12 | `test_task_files.py::test_input_files` |
| 12 | runs in the same second collide | S4 | #14 | `test_run_folder.py::test_runs_in_the_same_second_get_their_own_folders_in_order` |
| 13 | small models shown as `0 GB` | S5 | #15 | `test_model_table.py::test_sizes_in_decimal_units`; figures against `ollama list` / `ps` on jebel in S8's smoke test |
| 14 | `\|` breaks tables | S6 | #16 | `test_render.py` |
| 15 | tool docstrings don't match | S6 | #16 | `test_tool_schemas.py::test_schema_describes_the_tool_and_every_parameter` |
| 16 | `ps` uses a private method | S5 | #15 | `test_connection.py::test_ps_uses_the_public_method` |
| 17 | connection errors handled twice | S5 | #15 | `test_connection.py`; `test_fakes.py` (the fake fails like `ollama` 0.6.5) |
| 18 | startup and exit errors | S3 | #13 | `test_config.py` (invalid file exits 2, one line); `test_runloop.py::test_ctrl_d_ends_the_loop` |
| 19 | three default models | S7 | #17 | `test_config.py::test_shipped_config_equals_the_defaults` |
| 20 | `log.root_folder` unused | S4 | #14 | `test_run_folder.py::test_harness_writes_the_log_where_the_config_says` |
| 21 | launcher problems | S0, S3, S7 | #10, #13, #17 | CI launcher step; `test_config.py::test_launcher_passes_every_argument_to_the_harness`; `test_launcher.py` |
| 22 | mixed time units | S5 | #15 | `test_stats.py::test_durations_are_in_seconds` |
| 23 | different run-folder formats | S4 | #14 | `test_run_folder.py::test_query_run_folder`, `::test_dialog_run_folder`, `::test_task_run_folder` |
| 24 | tool sets per mode undocumented | S7 | #17 | README ("Commands", "Tools"); documentation, no test |
| 25 | pyright ignores a missing folder | S0 | #10 | `pyrightconfig.json`; configuration, no test (pyright is not in CI, W2) |
| 26 | mixed error formats and output | S1, S6 | #11, #16 | `test_display.py::test_no_hand_made_error_displays`; `test_tool_schemas.py::test_search_internet_returns_json` |
| 27 | typos and stale text | S2, S8 | #12, #18 | the docstring (S2); `ChatRole.ASSISTANT`: a leftover misspelling would fail `test_import.py` |
| 28 | unused `system_message` | S1 | #11 | `test_tether.py::test_system_prompt_only_when_given` |
| 29 | no check for duplicate tool names | S1 | #11 | `test_tool_logic.py::test_duplicate_tool_names_make_load_tools_raise` |
| 30 | no tests | S0, then every stage | #10–#18 | `tests/`, run by CI on Python 3.10 and 3.14 |
| 31 | no argument validation | S3 | #13 | `test_commands.py` |
| 32 | dependencies | S0 | #10 | CI installs the exact pins on 3.10 and 3.14 |
| 33 | unbuilt specification items | S8 | #18 | `docs/SPECIFICATION.md` status lines (W14); documentation, no test |
| 34 | binary inputs skipped silently | S2 | #12 | `test_task_files.py::test_input_files` (binary and Latin-1 files named) |
| D1 | model-table code | S5 | #15 | `test_model_table.py` |
| D2 | run-folder code | S4 | #14 | `test_run_folder.py` |
| D3 | tool list passed twice | S1 | #11 | `test_tether.py::test_follow_up_requests_get_the_same_tools` |
| D4 | config defaults written three times | S7 | #17 | `test_config.py::test_shipped_config_equals_the_defaults` |
| D5 | `tools_for_tag` | S1 | #11 | deleted; `test_tool_logic.py::test_load_tools_filters_by_tag` covers the filter that stays |
| D6 | system-prompt check twice | S2 | #12 | one `try`/`except`; `test_task_files.py::test_task_run_extracts_a_markdown_file_with_a_code_block_whole` runs it |
| D7 | unused `name` property | S3 | #13 | `test_commands.py::test_every_usage_starts_with_the_command` (no command has `name`) |
| D8 | hard-coded usage strings | S3 | #13 | `test_commands.py::test_every_usage_starts_with_the_command` |
| D9 | copied maths tools | S6 | #16 | `test_tool_schemas.py` (by test, W13) |
| D10 | error display by hand | S1, S6 | #11, #16 | `test_display.py::test_no_hand_made_error_displays` |
| D11 | `safe_get` / `safe_divide` per chunk | S5 | #15 | `test_stats.py::test_missing_fields_count_as_zero` |
| D12 | scattered separators | S6 | #16 | `test_display.py::test_rules_are_one_width` |
| D13 | split and rejoin that does nothing | S2 | #12 | `test_task_files.py::test_task_run_extracts_a_markdown_file_with_a_code_block_whole` (the prompt holds the file block) |
| — | dead code | S1, S3, S7, S8 | #11, #13, #17, #18 | deleted: unused imports (S1, S2, S5), `runloop`'s dead branches and `ListToolsCommand.__init__` (S3), `Config(cast=[Enum])` and the `default_factory` lambdas (S7), `OllamaModel`, `display_markdown`, `write_lines_to_text_file_async` (S8); `tools_for_tag` (S1). `pyflakes src tests` reports nothing but the deliberate `readline` import |

Every item from the independent review of this plan, where it went, and what
covers it.

| Item | Short label | Where | PR | Covered by |
| --- | --- | --- | --- | --- |
| E1 | streaming chat raises raw `httpx.ConnectError` | "What was checked", W1, S5 | #10, #15 | `test_fakes.py::test_unreachable_stream_raises_connect_error_when_read`; `test_connection.py::test_streamed_chat_that_cannot_connect` |
| E2 | S0 couldn't start the launcher | W11, S0 | #10 | CI launcher step (first line, `./yoke help`) |
| E3 | `.` and `a/..` accepted; one failed write skips the rest | W5, S2 | #12 | `test_task_files.py::test_unsafe_paths_are_refused`, `::test_one_failed_write_does_not_stop_the_rest` |
| E4 | model-style nested fences still cut short | W6 (both), S2 | #12 | `test_markdown_files.py::test_model_style_nested_fences_keep_both_files_whole`; `test_task_files.py::test_task_run_extracts_a_markdown_file_with_a_code_block_whole` |
| E5 | capped loop leaves unanswered tool calls | W4, S1 | #11 | `test_tether.py::test_capped_dialog_turn_leaves_a_valid_history_for_the_next_turn`, `::test_tool_calls_in_the_last_request_are_answered_too` |
| E6 | model-table test couldn't be built | S5 | #15 | `test_model_table.py::test_model_without_size_or_details_gives_a_row`, `::test_ps_table_converts_size_vram` |
| E7 | `use-model foo` refused when `foo:latest` exists | S3 | #13 | `test_commands.py::test_use_model_accepts_a_name_without_latest` |
| G1 | no way to name a local config | W17, S3, S8 | #13, #18 | `test_config.py::test_named_config_is_loaded`, `::test_launcher_passes_every_argument_to_the_harness`; the smoke test runs with `--config` |
| G2 | Ctrl-C silently cancels the next command; Ctrl-D in `dialog` | W16, S3 | #13 | `test_runloop.py` (Ctrl-C at the prompt, a real `SIGINT` mid-request, Ctrl-C and Ctrl-D in `dialog`); by hand in a pseudo-terminal (#13) and on jebel (#18) |
| G3 | dotfiles, harness paths, non-UTF-8 input | W18, S2 | #12 | `test_task_files.py::test_input_files` |
| G4 | raw log loses the tool rounds | W8, S4 | #14 | `test_run_folder.py::test_every_tool_round_is_logged_under_its_own_header` |
| G5 | whitespace lost inside JSON arguments | W9, W15, S3 | #13 | `test_runloop.py::test_call_tool_json_keeps_inner_whitespace` |
| G6 | unused `tabulate`; Python 3.10 untested | W2, W10, S0 | #10 | CI matrix 3.10 and 3.14; `tabulate` removed |
| G7 | tests that couldn't fail or needed unnamed setup | S0, S1, S3, S4 | #10, #11, #13, #14 | the launcher check runs `./yoke help`; `call-tool` tests patch `load_tools`; `builtins.input` patched; `new_run_folder(now=...)` |
| I1 | test schemas through Ollama's converter | W13, S6 | #16 | `test_tool_schemas.py` |
| I2 | one size unit, labelled to match | S5 | #15 | `test_model_table.py::test_sizes_in_decimal_units` |
| I3 | `display_error` from S1; split the old S6 | S1, S6, S7 | #11, #16, #17 | `test_display.py` |
| I4 | CRLF round trip; unmarked blocks | W6, S2 | #12 | `test_markdown_files.py` (CRLF cases, `::test_marker_inside_unmarked_block_is_not_extracted`) |
| I5 | small inaccuracies (`-10` sorting, `divide`'s docstring, `collections.abc`) | W7, W10, S6 | #10, #14, #16 | `test_run_folder.py` (two-digit suffixes sort); `test_tool_schemas.py`; `typing_extensions` gone (S0) |

## Order and size

The stages run in order, S0 to S8. Each is one PR of a few hundred lines at most,
tests included. S0 comes first because nothing can be tested until the harness
compiles. S1 and S2 come next because they are about crashes and safety. S3 changes
every command's signature, so it comes before S4–S6, which touch the commands again.
S6 and S7 come after S1–S5 because they change the console output and the README,
which the earlier stages touch too.
