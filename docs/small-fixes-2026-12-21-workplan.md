# Workplan: four small fixes seen in the live checks (2026-12-21)

**Status: finished 2026-12-21.** U1 #27, U2 #28, U3 #29, U4 #30 (the live check below).

Four problems seen in the live checks on jebel (code-review S8 and request-settings
R3), listed as open in [`handover.md`](handover.md):

1. `ps` with no model loaded prints nothing at all.
2. At 80 columns, `ps` cuts its cell text short (`qwen3.6:3…`).
3. Streamed thinking isn't ended with a newline, so the next line (the stats lines,
   an error) carries on from the end of it.
4. A task names every `__pycache__/*.pyc` file under its `files/` as skipped.

Decisions are numbered **N1–N6** and stages **U1–U4**, so they don't clash with the
earlier plans' W, S, O, K, R and Q numbers.

## What was checked while writing this plan

### Issue 1: `ps` with nothing loaded

`PSCommand.execute` (`src/harness/command/commands/ps.py`) passes the response to
`model_table` → `dict_list_to_markdown_table`, which returns `""` for an empty list
(`src/markdown/render.py`), and an empty markdown document prints nothing.
`list-models` goes the same way and prints nothing for a server with no models.

### Issue 2: `ps` at 80 columns

Reproduced at width 80 with the default model's `ps` row:

```
 context_l…    model        name     parameter…  quantizat…   size    size_vram
   32768     qwen3.6:3…  qwen3.6:3…    35.5B       Q4_K_M    22.3 GB   0.0 MB
```

The causes:
- Seven columns, two of them duplicates: `model` and `name` hold the same string.
- Long headings: `context_length`, `parameter_size`, `quantization_level`,
  `size_vram`.
- Rich's markdown tables share the width out between the columns and cut each cell
  with `…`. There is no setting to keep one column whole.

With `name` dropped and short headings (`context`, `params`, `quant`, `vram`), the
row fits in 80 columns, even with an `until` column added (see N2):

```
           model             context  params  quant    size     until     vram
 qwen3.6:35b-a3b_think-code   32768   35.5B   Q4_K_M  22.3 GB  16:45:02  0.0 MB
```

A longer name such as `hf.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:Q4_K_M` is
still cut short, in `list-models` too, which also shows `model` and `name` both.

### Issue 3: lines after thinking

`tether.prompt` (`src/harness/tether.py`) prints the stream with `print()`:
- **Thinking:** printed as it arrives, with `end=""` and no heading.
- **Answer:** the first content chunk prints a newline and the response rule, so a
  reply with an answer looks right.
- **Stats:** after the stream, the stats lines go out with `print()`.

The line is left open in these cases:
- **Thinking, then tool calls and no answer** (a tool round): the stats line starts
  on the last line of the thinking.
- **Thinking, then a cut-off** (`done_reason: "length"`): as above. This is the case
  the S8 smoke test saw.
- **Thinking, then a failure or Ctrl-C:** the `error:` or `cancelled` line from the
  one handler starts on the same line.

Also seen in R3: thinking starts straight after the `settings for ...` and `note:`
lines, with nothing between them, so it is hard to tell where thinking begins.

### Issue 4: `__pycache__` in a task's `files/`

`input_file_paths` (`src/harness/task/task_logic.py`) takes every regular file under
`files/` except anything inside `.git`; code-review decision W18 made dotfiles
count. `load_input_files` then names each binary or non-UTF-8 file as skipped. R3 copied
`src/` into `files/` and got 39 `skipped: .../__pycache__/....pyc (binary)` lines,
more than the files actually sent.

## Decisions

Each is settled here, with the alternatives weighed. Any can be reopened before its
stage starts.

### N1. An empty listing says so in one line

- **Chosen:**
  - `ps` with nothing loaded prints `no models loaded`
  - `list-models` with no models prints `no models on the server`

  Both use `display_plain`; the commands check `response.models` before building a
  table, and still return success.
  - Pros: an empty answer can't be mistaken for a hang or a lost connection, and
    the commands keep one code path for errors (the one handler).
  - Cons: none.
- Alternative: **print the table headings with no rows.**
  - Pros: the same shape every time.
  - Cons: headings with no rows read as a rendering fault; rich prints an empty
    table as a stray box.
- Alternative: **make `dict_list_to_markdown_table` return a placeholder.**
  - Pros: one place.
  - Cons: the table renderer doesn't know what the rows are, so it can't say "no
    models loaded"; other callers (the task header table) never pass an empty list.

### N2. `ps` and `list-models` show fewer, shorter columns

- **Chosen:**
  - **`ps`:** `model`, `context`, `params`, `quant`, `size`, `vram`, `until`.
    - `model` comes first; `name` is dropped (it is a copy of `model`).
    - `until` is `expires_at` as local time, `HH:MM:SS`, or empty if not given:
      when the server will unload the model. With a reload costing about a minute,
      it is worth seeing.
  - **`list-models`:** `name` is dropped; the other columns stay (`model`, `size`,
    `format`, `family`, `params`, `quant`).
  - The renamings live in each command's `KEY_MAP`, as `list-models` already does
    for `params` and `quant`.
  - Pros: the default model's row fits in 80 columns uncut; no information is
    lost, since `name` repeats `model`.
  - Cons: `until` is one more column; the headings no longer match the API's field
    names.
- Alternative: **only drop `name`.**
  - Pros: smallest change.
  - Cons: the long headings still squeeze the cells at 80 columns.
- Alternative: **copy the `ollama ps` CLI's columns** (`NAME`, `ID`, `SIZE`,
  `PROCESSOR`, `CONTEXT`, `UNTIL`).
  - Pros: familiar.
  - Cons: `PROCESSOR` ("100% CPU") is built by the CLI from `size` and
    `size_vram`, which the harness would have to recompute; `ID` (a digest prefix)
    is of no use here.

### N3. The model column is never cut short; it folds

- **Chosen:**
  - `model_table` builds a `rich.table.Table` instead of a markdown string.
  - The `model` column has `overflow="fold"`, so a name too long for its share wraps
    onto a second line in the cell, whole. The other columns are `no_wrap=True`.
  - The table uses the same plain look as now: a heading rule, no box.
  - `ps` and `list-models` print it with `console.print`.
  - Pros: every name is shown in full at any width, including long `hf.co/...`
    names.
  - Cons: model tables stop going through markdown, unlike the other tables (help,
    `list-tasks`, the task header); the table tests check `Table` cells instead of
    markdown text.
- Alternative: **keep markdown and accept `…` for long names.**
  - Pros: no change beyond N2.
  - Cons: a name cut short can't be copied into `use-model`, and the table is
    where you look a name up.
- Alternative: **print model tables as plain fixed-width text** (no rich table).
  - Pros: never cut short.
  - Cons: the terminal wraps whole rows when they are too wide, which breaks the
    columns; alignment would be hand-rolled.

### N4. Thinking gets its own rule, and the stream always ends its line

- **Chosen:**
  - `tether.prompt` keeps track of whether the cursor is at the start of a line
    (the last character printed was `\n`, or nothing was printed).
  - An `end_line()` helper prints a newline only when it isn't. It runs:
    - before the response rule
    - before the stats lines
    - in the `finally`, so after a failure or Ctrl-C the `error:` or `cancelled`
      line starts on its own line
  - The first thinking chunk is preceded by a thinking rule, `THINKING_RULE = "~"`,
    added to `markdown/display.py` next to the response, command and tool rules.
    The response rule then separates thinking from the answer, as now.
  - Pros: every case in "Issue 3" ends cleanly; it is clear where thinking starts;
    one helper instead of scattered `print()` calls.
  - Cons: one more rule style to learn.
- Alternative: **always print a newline after the stream.**
  - Pros: one line of code.
  - Cons: when the stream already ended with `\n`, it leaves a blank line; it
    doesn't cover the failure path unless that is in the `finally` too; thinking
    still has no visible start.
- Alternative: **end the line only, with no thinking rule.**
  - Pros: smaller.
  - Cons: leaves the R3 observation (no visible start of thinking) open.

### N5. Stream output stays on `print()`, for now

- **Chosen:** the stream keeps writing to stdout with `print()`, and the tests keep
  using `capsys`; N4 only adds line tracking.
  - Pros: small change; the existing `test_tether.py` tests carry over.
  - Cons: stream output and console output (rules, errors through `display_*`) are
    still two writers to the same terminal.
- Alternative: **move the stream to the rich console** (`console.print(text,
  end="", soft_wrap=True, markup=False, highlight=False)`).
  - Pros: one writer; tests could read `RecordingConsole`.
  - Cons: a wider change than these fixes need, touching every stream test; the
    right time is if the stream ever gets styled.

### N6. `__pycache__` folders are skipped silently, as `.git` is

- **Chosen:**
  - `input_file_paths` skips any path with a part in
    `SKIPPED_FOLDERS = frozenset({".git", "__pycache__"})`, by exact folder name, at
    any depth, without a message.
  - Files that are skipped because they are binary or not UTF-8 are still named one
    by one (W18), since those are files someone may have meant to send.
  - The README's task section lists both folders.
  - Pros: the R3 noise goes away; a `__pycache__` folder only ever holds the
    interpreter's own caches, never input; `.git` already set the pattern.
  - Cons: one more fixed rule, which a user may not expect (the README says so).
- Alternative: **follow the folder's `.gitignore`.**
  - Pros: general; also skips `.venv`, `node_modules` and build output.
  - Cons: needs a gitignore-matching dependency (`pathspec`) or `git check-ignore`
    per file; `files/` is often a copy without its `.gitignore`; it changes W18
    (dotfiles and ignored files count) beyond this fix. It could be its own plan.
- Alternative: **collapse the skipped-file lines into one summary line.**
  - Pros: quiet for any kind of binary file.
  - Cons: the `.pyc` files would still be read only to be dropped; one long line of
    names is no easier to read than many short ones.
- Alternative: **a configurable skip list in `yoke.config.json`.**
  - Pros: users choose.
  - Cons: config for a problem with one known cause; can come later.

## Stages

One stage = one branch = one PR, squash-merged before the next starts, with tests
for what it changes, as in the earlier plans.

### U1: `ps` and `list-models`: empty listings, columns, full names (N1–N3)

- `ps.py`, `list_models.py`:
  - the empty-listing lines (N1)
  - the columns and `KEY_MAP`s (N2)
  - `until` formatted from `expires_at`
- `model_table.py`: returns a `rich.table.Table` (N3); the commands print it with
  `console.print`.
- README: the `ps` and `list-models` lines in the Commands section.

Tests (`tests/test_model_table.py`, `tests/test_commands.py`):
- `ps` with nothing loaded prints exactly `no models loaded` and returns success;
  `list-models` with no models prints exactly `no models on the server`
- neither table has a `name` column; the headings are as in N2
- the default model's `ps` row printed by a `RecordingConsole` of width 80 holds the
  whole name `qwen3.6:35b-a3b_think-code` and no `…`
- a 53-character `hf.co/...` name at width 80: every character appears, in order,
  across the folded lines, and there is no `…`
- `until` is `HH:MM:SS` in local time, and empty when `expires_at` is missing
- the existing size and missing-details tests carry over, checking `Table` cells

### U2: thinking rule and line ends (N4, N5)

- `tether.py`: line tracking, `end_line()`, the thinking rule before the first
  thinking chunk, and `end_line()` in the `finally`.
- `markdown/display.py`: `THINKING_RULE`.

Tests (`tests/test_tether.py`, with `capsys`):
- **thinking then an answer:** thinking rule, thinking, newline, response rule,
  answer, newline, response rule, stats
- **an answer with no thinking:** output exactly as today (no thinking rule)
- **thinking then tool calls:** the stats line starts at the start of a line
- **thinking then a cut-off** (`done_reason: "length"`): the same
- **thinking ending in `\n`:** no blank line before the stats
- **a stream that fails mid-thinking:** stdout ends with `\n`. The same with a
  `Wait` step and cancellation.
- **two tool rounds with thinking:** each round's thinking gets its rule

### U3: skip `__pycache__` (N6)

- `task_logic.py`: `SKIPPED_FOLDERS`, used by `input_file_paths`.
- README: the task section's list of what is sent and what is skipped.

Tests (`tests/test_task_files.py`):
- `files/__pycache__/a.pyc` and `files/pkg/__pycache__/b.pyc` are not loaded and not
  named
- `files/__pycache__.txt` and `files/my__pycache__/x.py` are loaded (exact folder
  name only)
- `.git` is still skipped
- a binary file elsewhere is still named as skipped (W18)

### U4: live check on jebel

Run with a local config, after checking jebel's 65/65 W limits and `free -g`.
- `ps` before anything is loaded: `no models loaded`.
- `? Reply with one word: hello`, with thinking on (the default model): the
  thinking rule appears, thinking is shown, then the response rule and the answer.
- `ps` at an 80-column terminal: the whole model name, `context` 32768 and an
  `until` time.
- `list-models` at 80 columns: every name whole.
- A tool round with thinking (`? what day of the week is it`): every stats line
  starts on its own line.
- The `summarise-code` task over a copy of `src/` that includes its `__pycache__`:
  no `skipped:` lines.
- Ctrl-C during thinking (in a pty): `cancelled` on its own line.

Record the transcript in the PR, and in this plan; mark the plan finished; update
the handover.

## Coverage

| Issue | Decisions | Stage |
| --- | --- | --- |
| 1. empty `ps` (and `list-models`) | N1 | U1, U4 |
| 2. `ps` cut short at 80 columns (and long names in `list-models`) | N2, N3 | U1, U4 |
| 3. lines after thinking | N4, N5 | U2, U4 |
| 4. `__pycache__` noise | N6 | U3, U4 |

## U4 result (2026-12-21, jebel)

The first attempt stopped when jebel lost power during the first query's model
load. The harness then waited with no message, because the client has no
timeout; that is recorded in the handover as an open item. jebel came back with
both power limits at 65 W and 29 GB available. The rerun was driven through an
80×40 pty, with the default model and nothing set in `models`:

| Step | Seen |
| --- | --- |
| `ps`, nothing loaded | `no models loaded` |
| `list-models` | both names whole, the widest line 70 columns; no `name` column |
| `? Reply with one word: hello` | a `~` rule, then the thinking, the response rule, `hello`, the response rule, the stats, each on its own line |
| `ps` | `qwen3.6:35b-a3b_think-code   32768   35.5B   Q4_K_M  22.3 GB  0.0 MB  18:56:41`, 78 columns, whole |
| `? what day of the week is it` | two tool rounds; each round's thinking under its own `~` rule, and the stats line starts on a new line after thinking that ended in tool calls; answered "Today is Monday." (correct) |
| `! r4-short r4`, `files/` holding `task_logic.py` and `__pycache__/task_logic.cpython-314.pyc` | no `skipped:` line; one file embedded; answered `task_logic.py` |
| `? Write a 300-word essay about rivers`, Ctrl-C during thinking | `**Analyze^C`, then `cancelled` on its own line, then the prompt |
| Ctrl-D | exit 0 |

Afterwards jebel had 7 GB available and no swap.

