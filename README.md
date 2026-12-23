# Yoke

Yoke is a command-line harness for driving a local [Ollama](https://ollama.com)
language model through structured, file-based workflows. It keeps system prompts,
user specifications, input files, and generated outputs cleanly separated on
disk, and adds tool-calling, reusable task templates, and an interactive REPL on
top of the raw model.

## Requirements

- Python 3.10 or later (CI tests 3.10 and 3.14)
- A reachable Ollama server with at least one model pulled

The default model, `qwen3.6:35b-a3b_think-code`, is `qwen3.6:35b-a3b` with a
32k-token context window (Ollama's default is 4096, which a task with a few input
files and the model's thinking can fill before it answers) and Qwen's sampling
settings for thinking and coding. Build it on the Ollama server from the Modelfile
in the repo:

```
ollama pull qwen3.6:35b-a3b
ollama create qwen3.6:35b-a3b_think-code -f setup/model_files/qwen3/qwen-3x6_35b_a3b/qwen-3x6_35b_a3b-think-code
```

It shares the base model's weights, so it adds no disk space; the larger context
adds about 0.7 GB of memory when it is loaded. Any other model can be named with
`ollama.default_model` or chosen at runtime with `use-model`.
- `arp-scan` (optional, only for the `arp-scan` helper in the launcher script)

Runtime dependencies are pinned in `requirements.txt` (`ollama`, `httpx`,
`pydantic`, `dacite`, `aiofiles`, `rich`); development dependencies (`pytest`,
`pytest-asyncio`) in `requirements.dev.txt`.

## Install

The `yoke` launcher script wraps virtual-environment setup and execution. Run it
as `./yoke`:

```
./yoke install     # create .venv and install runtime + dev requirements
./yoke clean       # remove __pycache__ folders and .pytest_cache
./yoke help        # list the launcher's commands
```

This creates `.venv/` in the repository root and installs everything into it.

## Configure

Configuration is read from `yoke.config.json` in the working directory, or from
the file named with `--config`. If `yoke.config.json` is missing it is created with
the defaults on first run; a file named with `--config` must exist. An invalid file
stops the harness with one line saying what is wrong.

The defaults are defined in one place, `src/config.py`, and the shipped
`yoke.config.json` is a copy of them (a test checks that the two agree). The
settings:

- `ollama.host` / `ollama.port`: where the Ollama server is listening
- `ollama.default_model`: the model selected at startup (change it at runtime
  with `use-model`)
- `ollama.connect_timeout_s`, `ollama.read_timeout_s`,
  `ollama.dead_server_after_s`: when to give up on the server (see
  [Timeouts](#timeouts))
- `folders.system`: root of the task template tree
- `folders.user`: root of user specifications and generated output
- `log.root_folder`: where the raw log of every model request goes (see
  [Log](#log))
- `harness.max_tool_rounds`: how many rounds of tool calls one request may make
  (see [Tools](#tools))
- `harness.show_waiting`: the status line while waiting for a reply (see
  [Output](#output)); `false` turns it off
- `models`: what each request is sent with, per model (see
  [Request settings](#request-settings))

To point at another server without editing the shipped file, keep a local copy
and name it:

```
./yoke --config my.config.json
```

### Request settings

`models` maps a model name to the settings its requests are sent with. The `"*"`
entry applies to every model; a model's own entry overrides it field by field
(`foo` and `foo:latest` find each other's entries):

```json
"models": {
  "*": {},
  "qwen3.6:35b-a3b": { "num_ctx": 32768, "think": true, "options": { "temperature": 0.6 } }
}
```

- `num_ctx`: the context window, in tokens (a positive integer)
- `think`: `true`, `false`, or a level, `"low"`, `"medium"` or `"high"`
- `options`: any other Ollama option (`temperature`, `top_k`, `top_p`, `min_p`,
  `num_predict`, `seed`, ...). Set `num_ctx` and `think` as their own fields, not
  here. An unknown option name gets a warning at startup, because the server
  ignores it silently.

A field left out (or `null`) is not sent, so the server's default applies: the
model's Modelfile `PARAMETER`, else Ollama's own. The shipped config sets nothing,
so the default model gets the 32k context from its Modelfile. A setting that is
sent wins over the Modelfile.

A task can carry settings of its own (see [Tasks](#tasks)). The harness prints the
settings in effect at startup, after `use-model`, and at the start of each task.

**Changing `num_ctx` reloads the model**, which takes about a minute for
`qwen3.6:35b-a3b` on a CPU server. The harness says so before such a request goes
out. Before a request it also warns if `num_ctx` exceeds the model's maximum
context, or if `think` is on for a model that doesn't list the thinking
capability. The request still goes out; the server decides.

Memory for the context comes on top of the weights. For `qwen3.6:35b-a3b` it is
about 20 KB per token: 32k costs about 0.7 GB, and 128k about 2.7 GB. Its maximum
context is 262144.

### Timeouts

The server sends nothing between a request and its first token. That gap covers
loading the model (about a minute for `qwen3.6:35b-a3b` on jebel) and evaluating
the whole prompt (about 50–70 tokens/s cold, so 7–11 minutes for a full 32k
prompt). A long silent wait is normal, so a dead server is detected another way:

- `dead_server_after_s` (default 60): TCP keepalive. While the server computes, its
  machine answers the keepalive probes; if the machine is gone (power cut, network
  down), the request fails after about this long with
  `lost connection to ollama at ...: no answer for 60 s`. `null` turns keepalive
  off.
- `connect_timeout_s` (default 10): a server that doesn't accept the connection
  gives `cannot reach ollama at ...`.
- `read_timeout_s` (default 3600): the longest wait for any bytes from the server,
  a backstop for a server whose process hangs. It gives
  `no response from ollama at ... for 3600 s`. An hour covers about 200k prompt
  tokens at jebel's speed. Raise it if `num_ctx` is near the model's maximum;
  `null` waits for ever.

Ctrl-C cancels a request at any time. Keepalive uses Linux's socket options in full;
on macOS there is no user timeout, and on Windows only the system's keepalive
timings apply, so there the read timeout is the backstop.

## Run

```
./yoke                     # start the interactive harness
./yoke --config FILE       # ... with another config file
./yoke test                # run the test suite (pytest; extra arguments go to pytest)
```

Starting the harness prints the command table and drops you at a prompt showing
the active model:

```
qwen3.6:35b-a3b_think-code >
```

Only the command name is case-blind; the rest of the line reaches the command
exactly as typed.

- `exit`, `quit` or Ctrl-D leave the harness.
- Ctrl-C at the prompt clears the line.
- Ctrl-C while a command runs (for example while a response streams) cancels that
  command and returns to the prompt. The cancelled request is still written to
  the log.

## Commands

| Command | Usage | Description |
| --- | --- | --- |
| `help` | `help` | Print the command table |
| `list-models` | `list-models` | List models available on the Ollama server: model, size (decimal GB / MB), format, family, params, quant. A long name wraps in its cell rather than being cut short |
| `list-tasks` | `list-tasks` | List task templates found under `system/task/` |
| `list-tools` | `list-tools` | List registered tools |
| `ps` | `ps` | Show models currently loaded by Ollama: model, context, params, quant, size, vram, and until (local time the server unloads it); `no models loaded` if none |
| `use-model` | `use-model [model]` | Switch the active model for the session; the name must be on the server (`foo` matches `foo:latest`) |
| `?` | `? [natural language query]` | One-shot query to the model, with every tool |
| `dialog` | `dialog` | Multi-turn conversation with message history, with the `LLM` and `TEMPORAL` tools |
| `!` | `! [task-name] [user-specification]` | Run a task template against a user specification, with no tools |
| `call-tool` | `call-tool [tool-name] [arguments as a JSON object]` | Invoke a registered tool directly, e.g. `call-tool divide {"dividend": 1, "divisor": 4}` |

Within `dialog`, enter `!new` to clear the conversation history, and `!exit` or
Ctrl-D to return to the main prompt. Ctrl-C at the dialog prompt clears the line;
during a response it cancels that turn, and the history stays as it was before it.

Errors are shown as one line starting `error:`. If the Ollama server can't be
reached, the command says `cannot reach ollama at host:port`.

## Tasks

A task pairs a reusable **system prompt** with a **user specification**.

```
system/
└── task/
    └── <task-name>/
        ├── system.md              # system prompt for the task
        └── settings.json          # optional request settings for the task

user/
└── task/
    └── <specification-name>/
        ├── specification.md       # the problem description
        ├── files/                 # optional supporting input files
        └── generated/
            └── <YYYYMMDD>/
                └── <HHMMSS>/      # one folder per run
```

Task names may be nested (any directory under `system/task/` containing a
`system.md`). Running `! <task-name> <specification-name>`:

1. Loads `system/task/<task-name>/system.md` as the system prompt.
2. Loads `user/task/<specification-name>/specification.md` and embeds the text
   files under `user/task/<specification-name>/files/` into the prompt:
   - every regular file, at any depth, **dotfiles included** (`.gitignore`,
     `.env`, ...), except anything inside a `.git` or `__pycache__` folder, which
     is skipped without a message. Don't put secrets there that the model
     shouldn't see
   - each named by its path relative to `files/` (`src/app.py`), the name the
     model is asked to use when it writes files back
   - in sorted order, so the prompt is the same from run to run
   - binary files and files that aren't valid UTF-8 are skipped, and each one is
     named on the console
3. Sends the request to the active model via
   `prompt_and_handle_tool_calls()` in `src/harness/tether.py`. Tasks get no tools.
   The request settings are the model's (see
   [Request settings](#request-settings)), with the task's own
   `system/task/<task-name>/settings.json` over them field by field, if it has
   one: e.g. `{"num_ctx": 65536}` or `{"think": false, "options": {"temperature": 0.2}}`.
   A bad `settings.json` stops that task with one `error:` line.
4. Writes the response into a timestamped run folder (see [Output](#output)).

Task templates included in this repository:
`check-health`, `distill-specification`, `find-and-fix-bugs`, `summarise-code`,
`write-code`.

## Queries and dialog

`?` writes its output under `user/query/<YYYYMMDD>/<HHMMSS>/` and `dialog` under
`user/dialog/<YYYYMMDD>/<HHMMSS>/` (one folder per turn), with the same layout as
tasks. `dialog` additionally carries a message history across turns.

## Output

On screen, a reply streams as it arrives. The model's thinking, if any, comes
first, under a `~~~~` rule. The answer follows between two `----` rules, and then
the token counts. Each of these starts on a line of its own, however the stream
ends (a tool call, a cut-off, an error or Ctrl-C).

Until the first piece of a reply arrives, which can take minutes for a model load
or a long prompt, one line shows what the harness is waiting for and for how long:

```
⠋ waiting for qwen3.6:35b-a3b_think-code: loading the model, 0:42
⠋ waiting for qwen3.6:35b-a3b_think-code: reading the prompt, 3:10
```

The phase comes from asking the server every 2 s which models are loaded. The
line appears after a second, is erased when the reply starts (or on an error or
Ctrl-C), and is shown only on a terminal: piped output gets none of it. When the
model had to be loaded first, the token counts are followed by
`model loaded in N seconds`.

Each run folder may contain:

| File | Contents |
| --- | --- |
| `output.md` | The model's response text |
| `thinking.md` | The model's reasoning trace, when the model emits one |
| `message_history.json` | The full message list for the exchange |
| `stats.json` | Timing and token counts for the run, and under `request` the settings it was sent with (`null` = not sent) |
| `files/` | Text files extracted from fenced code blocks in `output.md` |

Every run gets a new folder. A second run in the same second gets
`<HHMMSS>-02`, then `-03`, and so on, so the folders sort in order. The harness
prints the folder at the end of each run.

### Files in the model's response

A file in the response is a fenced code block whose previous line is its path
in bold inline code:

````
**`src/app.py`**
```python
print("hello")
```
````

The block's outer fence must be longer than any fence inside the file, as in
CommonMark: a markdown file that contains three-backtick blocks is wrapped in four
backticks. The `write-code` and `find-and-fix-bugs` prompts ask for this, and for a
language name on every inner opening fence. When a model uses three backticks
anyway, an inner fence that carries a language name (```` ```python ````) is taken
to open a nested block, and the bare fence after it to close that block, so the
file still comes back whole.

Files are written under the run's `files/` folder only. A path that is absolute,
leaves the folder (`../x`, or through a symlink) or names the folder itself is
refused and reported (`refused: <path> (outside files/)`); a file that can't be
written is reported as `failed:`; a block that never closes is written up to the
end of the response and reported as `unterminated:`. The other files are still
written.

## Log

Every request to the model is appended to `<log.root_folder>/<YYYYMMDD>.log`
(`log/` by default), every tool round included, and failed or cancelled requests
too. Each entry starts with a header line giving the time, the model, the tool
round, and the `think` and `options` sent (`null` = not sent), followed by the raw
response chunks.

## Tools

Tools are Python callables the model can invoke during `?` (every tool) and
`dialog` (the `LLM` and `TEMPORAL` tools), and that you can call directly with
`call-tool`. Tasks get no tools.

When a tool fails (an unknown tool name, arguments that don't fit, or an
exception), the model receives the text `error: <what happened>` as the tool's
result and can recover. A request may make at most `harness.max_tool_rounds`
rounds of tool calls (default 10); at the limit every pending call is answered
with an error, the model is asked once more with no tools, and the run is marked
failed.

The model sees each tool's schema, which Ollama builds from the function's
signature and the `Args:` section of its docstring; a test checks that every tool
and every parameter is described.

Each tool lives at
`src/harness/tool/tools/<group>/<name>/tool.py` and exposes a `new_tool()`
factory returning a `Tool(function, tags)`.

`load_tools(tags)` discovers every tool on disk; passing a list of `ToolTag`
values filters to matching tools, while no argument (or an empty list) returns
all of them.

Tags: `ARITHMETIC`, `EXTERNAL`, `INTERNET`, `LLM`, `MATHEMATICS`, `QUERY`,
`SEARCH`, `TEMPORAL`.

Built-in tools:

| Tool | Tags | Notes |
| --- | --- | --- |
| `add`, `subtract`, `multiply`, `divide` | `MATHEMATICS`, `ARITHMETIC` | Basic arithmetic |
| `get_current_date_time`, `get_day_of_week` | `TEMPORAL` | Current date/time helpers |
| `search_internet` | `SEARCH`, `INTERNET` | DuckDuckGo Instant Answer API |
| `query_llm` | `QUERY`, `LLM`, `EXTERNAL` | Proxies a query to an external LLM service; endpoint configurable via `YOKE_QUERY_LLM_URL` (default `http://localhost:8081`) |

## Project layout

```
src/
├── entrypoint.py                  # starts the asyncio run loop
├── config.py                      # YokeConfig, JSON load/save
├── request_settings.py            # num_ctx, think and options: merge and checks
├── common/file_utils.py           # async file IO, safe_child_path()
├── markdown/                      # parse / render / display markdown
├── model/model.py                 # dataclasses: Tool, RawPromptRequest, ...
└── harness/
    ├── yoke.py                    # command registry and REPL loop
    ├── interrupt.py               # Ctrl-C handling
    ├── run_folder.py              # new_run_folder(), save_run()
    ├── raw_log.py                 # the log of every request
    ├── model_check.py             # settings line; warnings against the model
    ├── client.py                  # the Ollama client: timeouts, TCP keepalive
    ├── waiting.py                 # the status line while waiting for a reply
    ├── tether.py                  # Ollama chat + tool-call handling
    ├── command/commands/          # one module per command
    └── tool/
        ├── tool_registry.py       # load_tools(), tag filtering
        ├── tool_logic.py          # call_tool()
        └── tools/                 # tool implementations

system/task/<name>/system.md       # task templates
user/task/<spec>/                  # user specifications and run output
user/query/<date>/                 # ? output
user/dialog/<date>/                # dialog output
log/                               # raw request log
tests/                             # pytest suite, with a fake Ollama client
docs/                              # reference notes
setup/                             # Ollama / model setup notes
```
