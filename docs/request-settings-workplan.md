# Workplan: setting `num_ctx` and `think` from config

**Status: finished 2026-12-21.** R0 #22, R1 #23, R2 #24, R3 #25 (the live check below).

The harness sends every chat request with Ollama's defaults, so the context size and
thinking can only be changed by building a model variant with a Modelfile (as #19 did
for `qwen3.6:35b-a3b_think-code`). This plan lets the config set them per request:
the unbuilt part of objective 1 in [`SPECIFICATION.md`](SPECIFICATION.md) ("set
additional arguments, e.g. think, from config"), which the code-review workplan
recorded rather than built (its W14).

Decisions are numbered **K1–K10**, stages **R0–R3**, and open questions **Q1–Q2**,
so they don't clash with the code-review workplan's W, S and O numbers.

## What was checked while writing this plan

- `ollama` 0.6.5 (the pin): `AsyncClient.chat(..., think=None, options=None, ...)`.
  `think` is `bool | str` (a level such as `"high"`); `options` is a mapping or an
  `Options` object. A mapping is sent as it is.
- The typed `Options` model has `num_ctx`, `temperature`, `top_k`, `top_p`,
  `presence_penalty`, `repeat_penalty`, `num_predict`, `seed`, `stop` and others, but
  **not `min_p`**, which the repo's Modelfile sets. Checking options against
  `Options` would refuse a setting the server accepts.
- `AsyncClient.show(model)` returns `capabilities` (e.g. `thinking`, `tools`) and
  `model_info`, which holds the model's maximum context
  (`<arch>.context_length`; 262144 for `qwen3.6:35b-a3b`).
- On jebel (2026-12-21): `qwen3.6:35b-a3b` has the `thinking` capability with levels
  `false, true` and thinks by default. Loaded at 4096 it uses 22 GB, at 32768 23 GB;
  the KV cache costs about 20 KB per token (10 full-attention layers, 2 KV heads of
  256), so 128k would add about 2.7 GB. A load takes about 2 minutes.
- **R0, checked on jebel on 2026-12-21** (Ollama 0.40.25, `qwen3.6:35b-a3b` and its
  32k variant; `tools/probe_request_settings.py`):

  | Probe | Result |
  | --- | --- |
  | request `num_ctx` 8192 on the variant (Modelfile 32768) | **the request wins**: `ollama ps` shows 8192 |
  | a different `num_ctx` from the loaded one | **the model reloads**: 60 s; server log `reloading model reason="runner options changed"` |
  | the same `num_ctx` again | no reload, 0.7 s |
  | `think` omitted, `true`, `"high"` | thinking on (about 550 characters before "ok", about 32 s); `"high"` is accepted on a model whose levels are `false, true` |
  | `think: false` | no thinking, 1.0 s |
  | `min_p` in `options` | accepted |
  | an unknown option | **accepted silently**: HTTP 200, only a server-log warning `invalid option provided` |
  | `num_ctx: "big"` | HTTP 500, `option "num_ctx" must be of type integer` (reaches the client as `ResponseError`) |

  Also seen: a request for the base model was served by the already-loaded variant
  with no reload, because the two share their weights and the `num_ctx` matched.

  So K4 (precedence) and K9 (`think: false`) hold. A changed `num_ctx` costs a
  reload, which K1 and K10 already assume. K2 changes: the server does not catch a
  mistyped option name, so the harness checks option names itself (below).

## Decisions

Each is settled here, with the alternatives weighed; any can be reopened before its
stage starts.

### K1. Settings are given per model, with a default entry

- **Chosen:** a new config section, `models`, mapping a model name to its request
  settings. A `"*"` entry applies to every model without its own entry; a model's own
  entry overrides `"*"` field by field.

  ```json
  "models": {
    "*": {},
    "qwen3.6:35b-a3b": { "num_ctx": 32768, "think": true }
  }
  ```

  - Pros: `num_ctx` is bounded by each model's memory and maximum context, so it
    belongs to the model; `use-model` switches settings with the model; a model with
    no entry behaves as today.
  - Cons: names must match exactly (`foo` and `foo:latest` are different entries,
    unless K1's lookup also tries `name:latest`, which it does, as `use-model` does,
    E7 of the code-review plan).
- Alternative: **one global set of settings.**
  - Pros: simplest.
  - Cons: a `num_ctx` that suits one model can exceed another's memory; switching
    models means editing the config.
- Alternative: **settings per command (`?`, `dialog`, tasks).**
  - Pros: tasks could get a larger context than queries.
  - Cons: Ollama reloads a model when `num_ctx` changes (to be confirmed in R0), about
    2 minutes on jebel, so alternating commands would reload it each time. Per-task
    settings are added on top of K1 instead (K10, Q2).

### K2. Typed fields for `num_ctx` and `think`, plus a pass-through `options`

- **Chosen:** each entry is a `RequestSettings` dataclass:
  - `num_ctx: int | None`
  - `think: bool | str | None`
  - `options: dict[str, Any]`, sent as further Ollama options (`temperature`,
    `min_p`, ...)

  `num_ctx` goes into the request's `options`; a key in `options` that also has a
  typed field is refused at load, so each setting has one place.
  - Pros: the two settings this plan is for are named, typed and checked; any other
    option works without a code change.
  - Cons: two ways to reach the options map (typed and pass-through).
- Alternative: **only a free `options` map, and `think`.**
  - Pros: one mechanism.
  - Cons: `num_ctx` gets no type check or bound check (K5).
- **Option names are checked at load, with a warning (revised after R0).** The
  server ignores an unknown option silently, so a typo (`temprature`) would do
  nothing unnoticed. A name that is neither a field of `ollama.Options` nor a known
  server option missing from it (`min_p`, `draft_num_predict`; `ollama-python`
  #829, unreleased, adds both) gets one warning line at load. It's a warning rather
  than a refusal, so an option newer than the pinned client still goes through.
- Alternative: **refuse names that aren't fields of `ollama.Options`.**
  - Pros: typos stop at load.
  - Cons: refuses `min_p`, which the server accepts, and every option newer than
    the pinned client.

### K3. Unset means "not sent"

- **Chosen:** a field that is `None` (or absent) is left out of the request, so the
  server's default applies: the Modelfile's `PARAMETER`, else Ollama's own default.
  The shipped `yoke.config.json` has `"models": {"*": {}}`, so nothing changes until
  a user sets something, and the default model keeps its Modelfile's 32k context.
  - Pros: no behaviour change by default; Modelfile variants (#19) keep working;
    the config only states what it overrides.
  - Cons: what a request actually used depends on the server too; K7 shows it.
- Alternative: **ship the 32k context in `yoke.config.json` and go back to the base
  model.**
  - Pros: the setting lives in the repo, not only in a model on the server.
  - Cons: undoes the owner's choice in #19 (and Q1 keeps the variant).

### K4. Precedence: request over Modelfile over server default

- **Chosen:** as Ollama applies them: a request option overrides the model's
  Modelfile parameter, which overrides the server default (`OLLAMA_CONTEXT_LENGTH`
  or 4096). R0 confirms this for `num_ctx` before anything is built on it.
  - Pros: the config always wins when it says something.
  - Cons: none beyond K3's.

### K5. Settings are checked at load and against the model

- **Chosen:**
  - at load (`config.py`, through `ConfigError`, exit code 2, one line):
    - `num_ctx` a positive integer
    - `think` a bool or one of `"low"`, `"medium"`, `"high"`
    - `options` a JSON object with no key that duplicates a typed field
    - an option name that isn't known gets a warning (K2)
  - before a request that sets `num_ctx` or turns `think` on, `client.show(model)`
    is read (once per model per session; as built in R2, not at startup, so startup
    makes no server calls and a task's own settings are checked too), and the
    harness:
    - warns if `num_ctx` exceeds the model's maximum context
    - warns if `think` is set for a model without the `thinking` capability

    These are warnings, not refusals: the request still goes out, and the server
    decides.
  - Pros: config mistakes stop at startup with a clear line; model mismatches are
    visible before a long request.
  - Cons: one extra `show` call per model per session.
- Alternative: **refuse a request that fails the model checks.**
  - Pros: stricter.
  - Cons: capability metadata can be wrong or missing for custom models; the server
    is the authority.

### K6. The settings travel with the request

- **Chosen:**
  - `tether.prompt` takes the effective `RequestSettings` and passes `think` and
    `options` to `client.chat`.
  - The commands resolve the settings for the current model with
    `settings_for(config, model)` and put them on `RawPromptRequest`, as they now
    pass `max_tool_rounds`.
  - Follow-up tool rounds and the capped final request use the same settings.
  - Pros: one place resolves, one place sends; tool rounds can't lose them (the
    same lesson as the code-review plan's G4).
  - Cons: `RawPromptRequest` gains a field.
- Alternative: **resolve inside `tether` from module state, as `raw_log` does.**
  - Pros: no field to thread.
  - Cons: hides which settings a request used, and complicates tests.

### K7. What a run used is recorded and shown

- **Chosen:**
  - each run folder gets the settings that were sent: `stats.json` gains a
    `request` object with `num_ctx`, `think` and `options`; unset fields are
    recorded as `null`
  - each raw-log header line names them too
  - at startup and after `use-model`, the harness prints one line, e.g.
    `qwen3.6:35b-a3b: num_ctx 32768, think true (config)`, or
    `... (server defaults)` when nothing is set
  - Pros: a run can be reproduced from its folder; the user sees what applies
    before waiting on a request.
  - Cons: the actual context in use (with K3, possibly the Modelfile's) shows only
    in `ps`.
- Alternative: **record nothing.**
  - Pros: smaller change.
  - Cons: a slow or truncated run can't be explained afterwards.

### K8. No runtime command to change settings, for now

- **Chosen:** settings come from the config file only. A `set` command (e.g.
  `set think off`) is left for later.
  - Pros: small scope; the config file is the one source.
  - Cons: changing `think` means editing the file and restarting.
- Alternative: **add `set num_ctx N` / `set think on|off` now.**
  - Pros: quick experiments.
  - Cons: session state that the config doesn't show; more commands to test.

### K9. Thinking turned off is handled like a model that doesn't think

- **Chosen:** with `think: false` the stream carries no `thinking`; nothing in
  `tether` changes, and `thinking.md` is simply not written. A test covers it.
  - Pros: no new path.
  - Cons: none.

### K10. A task can carry its own settings

- **Chosen:**
  - a task template may hold `system/task/<task>/settings.json`, with the same
    fields as a K1 entry (`num_ctx`, `think`, `options`)
  - for a task run, the settings are merged field by field, later winning: `"*"`,
    then the model's entry, then the task's file
  - the file is checked at load like the config (K5's load checks). A bad file stops
    that task with one `error:` line, not the harness.
  - K5's model checks apply to the merged result, and K7 records the merged
    settings, naming the task file in the startup-style line when it changed
    something (e.g. `... think true (task write-code)`)
  - if the task's `num_ctx` differs from what the model is loaded with, the harness
    says that the model will reload before the request goes out (R0 confirms that it
    does)
  - Pros: a task's needs (a long context for code, thinking for bug-finding) travel
    with its prompt in the repo; the K1 config still bounds each model; queries and
    dialogs are unaffected.
  - Cons: a task's `num_ctx` is model-independent, so it can exceed a smaller
    model's memory or maximum (K5 warns); a task that changes `num_ctx` costs a
    reload, about 2 minutes on jebel.
- Alternative: **a `tasks` section in the config, keyed by task name.**
  - Pros: every setting in one file; a local `--config` can override per machine.
  - Cons: the settings live apart from the prompt that needs them, and a task
    shared through the repo loses them.
- Alternative: **settings in the user specification folder** (`user/task/<spec>/`).
  - Pros: per job, not per template.
  - Cons: `user/` is mostly local and gitignored output; the same template would
    behave differently per spec for reasons the template doesn't show. It can be
    added as a later layer if wanted.

## Open questions

- **Q1. Should the default model stay the Modelfile variant
  (`qwen3.6:35b-a3b_think-code`, #19), or go back to the base model with
  `num_ctx` set in the shipped config?** **Answered 2026-12-21: keep the 32k
  variant as the default.** K3 stands: the shipped config sets nothing, and the
  variant's Modelfile supplies the 32k context.
- **Q2. Are per-task settings wanted?** **Answered 2026-12-21: yes.** Decision K10;
  built in R1 and R2.

## Stages

One stage = one branch = one PR, squash-merged before the next starts, with tests
for what it adds, as in the code-review workplan.

### R0: check the server's behaviour on jebel

No code. Short probes with `curl` against jebel, recorded in this plan's "What was
checked". Before starting, check jebel's 65/65 W limits and `free -g`.
- `num_ctx` in a request overrides the Modelfile's (`ollama ps` shows the context)
- changing `num_ctx` between requests reloads the model (time two requests)
- the response to `think: true`, `false`, `"high"`, and to an unknown option
- whether `min_p` in `options` is accepted

Each probe is a one-line prompt; the cost is mostly model loads (about 2 minutes
each). Done when every item is answered and K2, K4, K5 and K9 still hold; any that
doesn't is revised before R1.

### R1: config and request plumbing

- `config.py`:
  - `RequestSettings`, and `models: dict[str, RequestSettings]` on `YokeConfig`
    (default `{"*": RequestSettings()}`)
  - `settings_for(config, model)`, which merges `"*"` with the model's entry, and
    with `model:latest`'s entry for a name without a tag
  - the load-time checks of K5
- `RawPromptRequest.settings`; the commands fill it (K6); `tether.prompt` passes
  `think` and `options`; tool rounds and the capped final request reuse them.
- `tests/fakes.py`: `Request` records `think` and `options` (they are swallowed by
  `**_` today).
- Task settings (K10): `load_task_settings(system_root, task)` reads
  `system/task/<task>/settings.json` if present, with the same checks;
  `execute_task` merges it over `settings_for(config, model)`.
- Shipped `yoke.config.json` gains `"models": {"*": {}}`; the equality test keeps it
  in step.

Tests:
- merging: `"*"` alone, a model's entry over `"*"`, the `:latest` fallback, no entry
- nothing set sends neither `think` nor `options`
- `num_ctx` and `options` are merged into one options map
- every tool round and the capped final request carry the same settings
- invalid `num_ctx`, `think` or a duplicated key exits 2 with one line
- with `think: false` and no thinking chunks, there is no `thinking.md` (K9)
- task settings (K10):
  - a task's `settings.json` overrides the model's entry field by field, and a
    field it leaves out keeps the model's value
  - a task without the file sends the model's settings
  - a bad task file stops that task with one `error:` line, and the harness goes on
  - `?` and `dialog` never read task files

### R2: checks against the model, visibility, docs

- K5's `show()` check on first use, with warnings.
- K7: the startup / `use-model` line, `stats.json`'s `request` object, and the
  raw-log header; for a task, the line names the task file when it changed
  something, and says when a different `num_ctx` will reload the model (K10).
- README: the `models` section, task `settings.json` files and the merge order
  (K10), precedence over the Modelfile (K4), the reload cost of changing `num_ctx`,
  and memory per token for the default model.

Tests:
- `num_ctx` above the model's maximum warns once per model and still sends
- `think` on a model without `thinking` warns
- `stats.json` and the log header record the settings
- the startup line says `(config)` or `(server defaults)`
- a task whose `num_ctx` differs from the loaded context says the model will reload
  (`ps` faked)

The fake client gains `show()`.

### R3: live check on jebel

With a local config:
- `? hi` with `think: false` (no thinking shown)
- `? hi` with `think: true`
- the `summarise-code` task with `num_ctx` set for the base model
  `qwen3.6:35b-a3b`; it should answer as the 32k variant did
- a task with its own `settings.json` (e.g. `think: false`): the run records the
  task's settings
- `ps` shows the context
- `stats.json` and the log record the settings

Record the transcript in the PR. Before starting: 65/65 W and `free -g`.

## Coverage

| Item | Where |
| --- | --- |
| `num_ctx` from config | K1, K2, K6; R1 |
| `think` from config | K1, K2, K6, K9; R1 |
| other options (`temperature`, `min_p`, ...) | K2; R1 |
| behaviour unchanged by default | K3, Q1; R1 (shipped config) |
| per-task settings | K10, Q2; R1 (merge), R2 (visibility, reload notice) |
| mistakes caught early | K5; R1 (load), R2 (model) |
| what a run used | K7; R2 |
| server behaviour assumed by the plan | R0 |

## R3 result (2026-12-21, jebel)

Run against jebel with a local config (`qwen3.6:35b-a3b` as default model, with
`{"num_ctx": 32768, "think": false}` in its entry; scratch `system`/`user`
folders). Power limits read 65/65 W; 29 GB was available before and 7 GB after
(23 GB used once loaded); no swap.

| Step | Seen |
| --- | --- |
| startup | `settings for qwen3.6:35b-a3b: num_ctx 32768, think false (config)` |
| `? Reply with one word: hello` | `hello`, no thinking shown; first load |
| `ps` | context 32768 on the **base** model (the Modelfile default would be 4096) |
| `! r3-short r3`, task `settings.json` `{"num_ctx": 16384, "think": true}` | line `... num_ctx 16384, think true (config, then r3-short's settings.json)`; note `loaded with num_ctx 32768; this request asks for 16384, so the server reloads the model first`; thinking shown; "The capital of France is Paris." |
| `! summarise-code yoke-r3` (the 39 files of `src/`) | line back to `(config)`; reload note 16384 → 32768; 21,642 prompt tokens in 437 s and 1,013 generated in 414 s, `done_reason` stop, no thinking, `output.md` written |
| `ps` | context 32768 |
| `stats.json` `request` | `{num_ctx 32768, think false}`, `{16384, true}`, `{32768, false}` for the three runs |
| log headers | `think=false options={"num_ctx": 32768}`, `think=true options={"num_ctx": 16384}`, `think=false options={"num_ctx": 32768}` |
| Ctrl-D (end of input) | exit 0 |

No warnings were shown, as expected: 32768 and 16384 are within the model's maximum
(262144), and it has the thinking capability.

