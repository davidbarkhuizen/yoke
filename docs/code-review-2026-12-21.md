# Code review — 2026-12-21

A review of the whole of yoke at `e2cf575` (main, 2026-12-21), looking for logical
errors, inconsistencies, gaps, and code that is not DRY. Scope: everything under
`src/` (~1.7k lines), the `yoke` launcher, `yoke.config.json`, `pyrightconfig.json`,
`.zed/settings.json`, `README.md`, the task prompts under `system/task/`, and
`docs/SPECIFICATION.md`.

Method: every source file was read in full. Findings marked **(verified)** were
reproduced with a small script, run against `src/` with a stub in place of the
`ollama` package (there was no `.venv` to run the real dependencies). Finding 17
is marked **(unverified)**: it depends on the installed `ollama` version.

The review made no code changes. Line numbers refer to `e2cf575`.

## Summary

| Severity | Count | Headline |
| --- | --- | --- |
| Blocker | 1 | `src/harness/tether.py` does not compile, so the harness cannot start |
| Logic errors | 17 | Crashes on unknown tool names, model-controlled file writes outside the output folder, all input lowercased, truncated file extraction |
| Inconsistencies | 10 | Three different default models, unused log setting, broken launcher shebang and usage text |
| Gaps | 6 | No tests, no argument validation, unbuilt items in the specification |
| Not DRY | 13 | Duplicated model-table code, run-folder code, tool lists, config defaults |

## Blocker

### 1. `tether.py` does not compile (verified)

`src/harness/tether.py:1` is `from __future__ import barry_as_FLUFL`, a Python
joke import that makes `!=` a syntax error (it demands `<>` instead). The file
uses `!=` at lines 85, 100 and 148, so Python refuses it:

```
File "tether.py", line 85
    if responding_model and responding_model != model:
SyntaxError: with Barry as BDFL, use '<>' instead of '!='
```

`tether.py` is imported by `harness/yoke.py`, and through it by every command, so
the harness does not start. The import was added on 2026-06-21 (`cf09992`); `!=`
lines have been in the file since 2026-06-15 (`c284eeb`) and 2026-06-28
(`6b6bfc1`), so the harness has probably been broken since June. There are no
tests (finding 30), which is why nothing caught it.

**Fix:** delete line 1.

## Logic errors

### 2. All input is lowercased

`src/harness/yoke.py:27` applies `.strip().lower()` to the whole input line, not
only to the command name. Query text, task names, specification names, model
names (`use-model`) and `call-tool` arguments are all lowercased. Task folders or
models with capitals in their names cannot be addressed, and
`call-tool x {"flag": True}` becomes `true`, which `eval` then rejects with a
`NameError`.

**Fix:** lowercase only the command token.

### 3. An unknown tool name crashes the run

`src/harness/tool/tool_logic.py:21-28`: when no tool matches, the code prints
"cannot find a tool" and then still reads `matching_tool_fns[0]`. The resulting
`IndexError` is raised outside the `try`, so it ends the whole query. Language
models do invent tool names, so this will happen in normal use.

**Fix:** return an error string to the model when no tool matches.

### 4. Tool failures reach the model as the text `"None"`

When a tool raises an error (for example `divide` with a zero divisor),
`call_tool` returns `None`, and `src/harness/tether.py:180` sends the model
`str(None)`, the text `"None"`, instead of the error.

**Fix:** return the error message, so the model can recover.

### 5. The tool-call loop is unbounded

`prompt_and_handle_tool_calls` (`src/harness/tether.py:174`) loops for as long as
the model keeps requesting tools. A model stuck in a tool-calling loop never
returns.

**Fix:** cap the number of rounds (configurable), and report when the cap is hit.

### 6. A condition that is always true

`src/harness/tether.py:148`: `if rsp_content_text != 0` compares a string with
an integer, so it is always true and the closing separator always prints. The
intent was `len(rsp_content_text) != 0`.

### 7. A typo returns 9 instead of 0

`src/model/model.py:83`: `tokens_in_per_second` returns `9` when the prompt
evaluation duration is zero. The sibling `tokens_out_per_second` returns `0`.

### 8. Problems in `call-tool`

`src/harness/command/commands/call_tool.py`:

- Arguments are parsed with `eval()`. `json.loads` or `ast.literal_eval` would
  be safer, and would accept the same dictionary literals.
- With no arguments, `args[0]` raises an `IndexError`.
- Tools that take no arguments (`get_current_date_time`) cannot be called:
  `eval("")` is a `SyntaxError`, raised outside the `try`.
- The command reports success even when the tool failed, because `call_tool`
  returns `None` rather than raising.

### 9. The model can write files anywhere on disk (verified)

`src/harness/task/task_logic.py:165` writes each file extracted from the model's
output to `files_folder_path / text_file.path`, where the path comes from the
model. A path such as `../../etc/x` escapes the run folder, and an absolute path
replaces the folder entirely: `Path("gen/files") / "/tmp/evil"` is `/tmp/evil`.
Both were reproduced.

**Fix:** resolve the joined path and refuse any path that is absolute or does not
stay under `files/`.

### 10. Extracted files containing code blocks are cut short (verified)

The extractor in `src/markdown/parse.py:27` ends a block at the first closing
fence of any length, regardless of the opening fence. Rendering a file whose
content contains a fenced block (with `markdown_file_block_for_text_file`) and
parsing it back gave:

```
roundtrip: [('README.md', 'intro\n```python\nx=1')]
```

Everything after the inner block was lost. This affects every markdown file the
model generates that contains code, and the renderer has the same problem in
the other direction: it always opens with three backticks.

**Fix:** record the opening fence length and close only on a fence of at least
that length; in the renderer, use a fence longer than any run of backticks in
the content.

### 11. Input files without an extension are skipped (verified)

`src/harness/task/task_logic.py:104` collects input files with
`**/*.*`, which does not match `Makefile`, `Dockerfile`, `LICENSE` or other
extensionless files (`fnmatch("Makefile", "*.*")` is `False`). The README says
every text file under `files/` is embedded. The glob result is also not sorted,
so the order of files in the prompt can change from run to run.

**Fix:** glob `**/*`, keep regular files only, and sort.

### 12. Runs in the same second overwrite each other

Task, query and dialog output folders are named with one-second resolution
(`task_logic.py:202`, `query.py:34`, `dialog.py:46`). Two runs in the same second
write into the same folder.

### 13. Model sizes under 1 GiB show as `0 GB`

`list_models.py:25` and `ps.py:32` convert sizes with integer division by
`1024**3`, so any model smaller than 1 GiB is listed as `0 GB`.

### 14. Tables break when a value contains `|` (verified)

`dict_list_to_markdown_table` (`src/markdown/render.py`) does not escape `|` in
values. `[{"a": "x|y"}]` renders as `| x|y |`, which a markdown renderer reads as
two cells. Tool arguments and model output can contain `|`.

### 15. Tool descriptions don't match their parameters

Ollama builds the tool schema the model sees from each tool's signature and
docstring, matching `Args:` entries to parameters by name.

| Tool | Parameters | Docstring `Args:` |
| --- | --- | --- |
| `subtract` | `minuend`, `subtrahend` | `x`, `y` |
| `divide` | `dividend`, `divisor` | `x`, `y` |
| `get_day_of_week` | `iso8601_datum` | `datum` |

The model therefore receives missing or wrong argument descriptions. The maths
docstrings also say the tools return a float; they return a string.

### 16. `ps` uses a private Ollama method

`src/harness/command/commands/ps.py:15` calls `self.client._request(...)`
instead of the public `client.ps()`. A private method can change without notice
between `ollama` releases, and `requirements.txt` does not pin the version.

### 17. Connection errors are handled in two places (unverified)

`src/harness/tether.py:139` catches `httpx.ConnectError`;
`src/harness/command/command_logic.py:13` catches the built-in
`ConnectionError`. The two print different messages. Recent `ollama` releases
wrap the `httpx` error in `ConnectionError`, in which case the `tether.py`
handler is never reached. This could not be checked here, because the package
was not installed and `requirements.txt` does not pin the version.

### 18. Startup and exit errors

- A malformed `yoke.config.json` (bad JSON, or a field `dacite` rejects) crashes
  startup with a stack trace: `src/config.py:52-58` handles only
  `FileNotFoundError`.
- Pressing Ctrl-D at the prompt raises `EOFError`. `yoke()` in
  `src/harness/yoke.py:115` prints the stack trace and re-raises, and
  `src/entrypoint.py` does not catch it, so the trace prints twice.

## Inconsistencies

### 19. Three different default models

- `src/config.py:27`: `qwen3.6:35b-a3b`
- `yoke.config.json`: `qwen3-coderx30b-a3b-16k:latest`
- `README.md` shows `yoke.config.json` with `qwen3.6:35b-a3b`, which is not what
  the file contains.

### 20. The `log.root_folder` setting is never used

`config.log.root_folder` is never read. `src/harness/tether.py:145` writes raw
responses to a hard-coded `log.log` in the current working directory, appending
with no separator between runs.

### 21. Problems in the `yoke` launcher

- The first line is `#! /env/bin/bash`; that path does not exist, so running the
  script directly fails. (`#!/usr/bin/env bash` was probably intended.)
- The usage text says `. cli [...]`, not `. yoke`.
- The usage text lists a `yoke` option, which has no case of its own; it falls
  through to the default.
- `clean` runs `sudo find . -exec touch {} +`: it updates every file's
  timestamp as root and cleans nothing.
- The script is meant to be sourced (`. yoke`), so its functions stay defined in
  your shell afterwards. One of them is named `test`, which hides the shell's
  built-in `test` command for the rest of the session; the variable `option`
  also leaks.

### 22. Mixed time units

`PromptStats.load_duration_ms` (`src/model/model.py:75`) is in milliseconds;
every other duration in the class is in seconds.

### 23. Different run-folder formats

Tasks use `%Y%m%d_%H%M%S`; queries and dialogs use `%Y%m%d/%H%M_%S`.

### 24. Each mode gets a different tool set, undocumented

`?` gets every tool, `dialog` only the `LLM` and `TEMPORAL` tools, and tasks no
tools (`tools = []` in `task_logic.py:199`). The README describes `?` and
`dialog` as "tool-calling enabled" without saying which tools.

### 25. `pyrightconfig.json` ignores a folder that no longer exists

It ignores `user/specifications/**/files`; the folder is now `user/task/**/files`
(which `.zed/settings.json` already uses).

### 26. Mixed error formats and output channels

Error messages use several formats: `error, no task specified`,
`error: **...**`, `**error connecting...**`. Output mixes `print` (streamed
responses, tool results, `call-tool`) with `rich` markdown. The
`search_internet` tool prints debug lines (`print(url)`,
`print(response_json)`) and returns a Python dict converted with `str()`, not
JSON.

### 27. Typos and stale text

- `ChatRole.ASSISTENT` (`src/model/model.py:12`) is misspelled.
- The `extract_embedded_text_files_from_markdown` docstring says it returns a
  list of tuples; it returns `TextFile` objects.

### 28. An unused `system_message`

`src/harness/tether.py:40` builds `system_message` before checking whether the
system prompt is empty; when it is, the message is never used.

## Gaps

### 29. Nothing checks for duplicate tool names

`load_tools` does not check that tool names are unique; on a clash, `call_tool`
silently uses the first match.

### 30. There are no tests

`. yoke test` runs pytest from `src/`, which finds no tests and exits with code 5.
The README describes "the pytest suite". A single import test would have caught
finding 1.

### 31. Commands don't validate their arguments

- `?` with nothing after it sends an empty prompt.
- `use-model` accepts any name without checking that the model exists, and
  `switch_model` always returns `True`.
- The listing commands silently ignore arguments.

### 32. Dependencies

- `typing_extensions` is imported in `model.py`, `yoke.py` and `help.py` but is
  not in `requirements.txt`; it arrives only through other packages. Plain
  `typing` provides everything used.
- Nothing in `requirements.txt` is pinned (see findings 16 and 17).

### 33. Unbuilt items in `docs/SPECIFICATION.md`

Not built: setting `think` and other request arguments from config (objective 1),
the semantic context types (objective 2), and cancelling mid-response
(objective 4). Built: the check that the responding model matches the requested
one.

### 34. Binary input files are skipped silently

Binary files under `files/` are detected and dropped without telling the user
which files were left out of the prompt.

## Code that is not DRY

| # | Where | What repeats | Suggestion |
| --- | --- | --- | --- |
| D1 | `list_models.py`, `ps.py` | The same steps: drop fields, convert size to GB, flatten `details`, sort, render a table. The copies already differ (key renaming, alignment, padding). | One function taking the excluded fields, key map and alignment |
| D2 | `query.py:32-37`, `dialog.py:44-49`, `task_logic.py:202-205` | Compute a timestamped run folder, then write the response | `new_run_folder(root)` and one save path (also fixes 12 and 23) |
| D3 | `RawPromptRequest.tools` and the `tools` argument of `prompt_and_handle_tool_calls` | The tool list is passed twice; the first request uses one, the follow-up requests the other | Keep only `rq.tools` |
| D4 | `config.py`, `yoke.config.json`, `README.md` | Config defaults written three times, and already different (finding 19) | Defaults only in `config.py`; README refers to it |
| D5 | `load_tools(tags)` and `tools_for_tag` (`tool_registry.py`) | The same tag filter; `tools_for_tag` is unused | Delete `tools_for_tag` |
| D6 | `task_logic.py:67-80` | Checks that the system prompt exists, then catches `FileNotFoundError` for the same case, with a different message | Keep only the `try`/`except` |
| D7 | `name` property (`abstract.py` and several commands) | Overridden in several commands but never read; `call_tool.py` returns the command string again | Remove it, or show it in `help` |
| D8 | Usage strings | Hard-code the command name, except `task.py`, which uses `self.command` | Build usage from `self.command` |
| D9 | `tools/maths/{add,subtract,multiply,divide}` | Copied files; their docstrings have already drifted (finding 15) | One factory for binary operations, or at least corrected docstrings |
| D10 | Error display | `display_text_as_markdown(console, f"error: **...**")` written by hand everywhere (finding 26) | A `display_error(console, message)` helper |
| D11 | `safe_get` / `safe_divide` (`tether.py:111-124`) | Redefined for every streamed chunk; called with different defaults (`None` vs `0`); one field read directly (`chat_response["done_reason"]`) | Move to module level; build `PromptStats` in one function |
| D12 | Separators | `"-" * 80`, `"=" * 80` and `"-=" * 20` scattered across files | Named constants |
| D13 | `context_file_block_for_text_files` (`task_logic.py:22-42`) | Copies each `TextFile`, then splits and rejoins on `"\n"`, which changes nothing | `"\n".join(markdown_file_block_for_text_file(f) for f in text_files)` |

### Dead code

- `OllamaModel` (`src/model/model.py:17`), `display_markdown`
  (`src/markdown/display.py`), `write_lines_to_text_file_async`
  (`src/common/file_utils.py`), `tools_for_tag` (`tool_registry.py`).
- Unused imports in `call_tool.py`: `datetime`, `Path`,
  `write_prompt_response_elements_to_disk`, `prompt_and_handle_tool_calls`,
  `RawPromptRequest`.
- The redundant `ListToolsCommand.__init__`, which only calls `super()`.
- `Config(cast=[Enum])` in `config.py`: the config has no enums, so it does
  nothing.
- In `yoke.py`, the `try`/`except` around `split` (it cannot raise) and the
  `case []:` branch (empty input is skipped earlier).
- `field(default_factory=lambda: "log")` and similar for plain strings and
  integers in `config.py`; ordinary defaults suffice.

## Suggested order of work

1. **Blocker:** delete the `barry_as_FLUFL` import (finding 1). One line; the
   harness cannot start without it.
2. **Crashes and safety:** findings 3, 4, 5, 8 and 9.
3. **Correctness of input and output:** stop lowercasing input (2) and fix fence
   handling in the extractor and renderer (10).
4. **Tests:** a handful of pytest tests covering module import, the extractor,
   the table renderer, the tool registry and `call_tool`, so that a module that
   does not compile cannot go unnoticed again.
5. **Cleanup:** the remaining logic errors and inconsistencies, then D1–D13 and
   the dead code as one change.
