# Workplan: setting `num_ctx` and `think` from config

The harness sends every chat request with Ollama's defaults, so the context size and
thinking can only be changed by building a model variant with a Modelfile (as #19 did
for `qwen3.6:35b-a3b_think-code`). This plan lets the config set them per request:
the unbuilt part of objective 1 in [`SPECIFICATION.md`](SPECIFICATION.md) ("set
additional arguments, e.g. think, from config"), which the code-review workplan
recorded rather than built (its W14).

Decisions are numbered **K1–K9**, stages **R0–R3**, and open questions **Q1–Q2**,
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
- Not yet checked; these are R0's job:
  - does a request's `num_ctx` override the Modelfile's?
  - does a change of `num_ctx` reload the model?
  - what does the server do with `think: "high"` on a model whose levels are only
    `false, true`, with `think: false`, and with an option it doesn't know?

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
    overrides can come later on top of K1 (see Q2).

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
- Alternative: **check `options` against `ollama.Options`.**
  - Pros: typos caught at load.
  - Cons: refuses `min_p`, which the server accepts (see "What was checked"). The
    server's own reaction to unknown options is checked in R0 instead.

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
  - Cons: undoes the owner's choice in #19 without being asked; see Q1.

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
  - the first time a model is used in a session (startup or `use-model`),
    `client.show(model)` is read once, and the harness:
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

## Open questions

- **Q1. Should the default model stay the Modelfile variant
  (`qwen3.6:35b-a3b_think-code`, #19), or go back to the base model with
  `num_ctx` set in the shipped config?** Default if unanswered: keep the variant
  (K3).
- **Q2. Are per-task settings wanted** (e.g. a task folder holding its own
  `num_ctx` or `think`)? Default if unanswered: not in this plan; K1 leaves room for
  it.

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
- Shipped `yoke.config.json` gains `"models": {"*": {}}`; the equality test keeps it
  in step.

Tests:
- merging: `"*"` alone, a model's entry over `"*"`, the `:latest` fallback, no entry
- nothing set sends neither `think` nor `options`
- `num_ctx` and `options` are merged into one options map
- every tool round and the capped final request carry the same settings
- invalid `num_ctx`, `think` or a duplicated key exits 2 with one line
- with `think: false` and no thinking chunks, there is no `thinking.md` (K9)

### R2: checks against the model, visibility, docs

- K5's `show()` check on first use, with warnings.
- K7: the startup / `use-model` line, `stats.json`'s `request` object, and the
  raw-log header.
- README: the `models` section, precedence (K4), the reload cost of changing
  `num_ctx`, and memory per token for the default model.

Tests:
- `num_ctx` above the model's maximum warns once per model and still sends
- `think` on a model without `thinking` warns
- `stats.json` and the log header record the settings
- the startup line says `(config)` or `(server defaults)`

The fake client gains `show()`.

### R3: live check on jebel

With a local config:
- `? hi` with `think: false` (no thinking shown)
- `? hi` with `think: true`
- the `summarise-code` task with `num_ctx` set for the base model
  `qwen3.6:35b-a3b`; it should answer as the 32k variant did
- `ps` shows the context
- `stats.json` and the log record the settings

Record the transcript in the PR. Before starting: 65/65 W and `free -g`.

## Coverage

| Item | Where |
| --- | --- |
| `num_ctx` from config | K1, K2, K6; R1 |
| `think` from config | K1, K2, K6, K9; R1 |
| other options (`temperature`, `min_p`, ...) | K2; R1 |
| behaviour unchanged by default | K3; R1 (shipped config) |
| mistakes caught early | K5; R1 (load), R2 (model) |
| what a run used | K7; R2 |
| server behaviour assumed by the plan | R0 |
