# Handover

The current state only, for the next session. Rewrite this file rather than adding to
it. Last written 2026-12-23.

## State

- **The code-review workplan is finished.** Every stage, S0–S8, is merged (#10–#18).
  [`code-review-2026-12-21-workplan.md`](code-review-2026-12-21-workplan.md) has
  two coverage tables that give, for every finding and plan item, the PR that closed
  it and the test that covers it. The live smoke test on jebel passed; its transcript
  is in #18.
- **The request-settings workplan is finished.** R0–R3 merged (#22–#25):
  [`request-settings-workplan.md`](request-settings-workplan.md). `num_ctx`, `think`
  and any other Ollama option come from the config's `models` section (`"*"` plus
  per-model entries) and from a task's own `system/task/<task>/settings.json`.
  Unset fields are not sent, so the default model keeps its Modelfile's 32k (owner
  Q1). Each run records what was sent in `stats.json` (`request`) and in the log
  header. The live check on jebel passed; it is recorded in the plan.
- CI (GitHub Actions, Python 3.10 and 3.14) runs on every PR. Merge only when every
  check passes.
- There are no open branches or PRs.
- **`./yoke clean` (O3)** was not answered, so S7 made it a cache cleanup, with no
  `sudo` and no `touch`. If the timestamp reset was deliberate, it comes back under
  its own name.

## Open items

1. **Waiting on the next `ollama` release** (see below).
2. **Noted, not planned** (the client-timeout plan's "Not in this plan"; ask the
   owner first):
   - per-request timeouts
   - retrying a failed request

The client-timeout workplan is finished (#31–#33):
[`client-timeout-workplan.md`](client-timeout-workplan.md). The client sets
timeouts and TCP keepalive (`ollama.connect_timeout_s` 10,
`read_timeout_s` 3600, `dead_server_after_s` 60), so a server that vanishes
mid-request fails with one line after about a minute.

The waiting-indicator workplan is finished (#34–#36):
[`waiting-indicator-workplan.md`](waiting-indicator-workplan.md). On a terminal,
`harness/waiting.py` shows `waiting for MODEL: loading the model, 0:42` (or
`reading the prompt`) until the first chunk, from `ps` every 2 s; the stats add
`model loaded in N seconds`; `harness.show_waiting` turns the line off. Not done
(A7): a time-remaining estimate.

The small-fixes workplan is finished (#26–#30):
[`small-fixes-2026-12-21-workplan.md`](small-fixes-2026-12-21-workplan.md).

## Facts to keep in mind

- Pins: `ollama` 0.6.5, `httpx` 0.29.0, all at their latest releases on 2026-12-21.
  The fake client (`tests/fakes.py`) copies their failure modes; recheck them if a
  pin moves.
- **Waiting on the next `ollama` release** (0.6.6 or 0.7, not out on 2026-12-21).
  Unreleased changes on `ollama-python` main:
  - #827: a stream that closes before `done` raises `ResponseError`. Copy this in
    the fake, and add a test.
  - #829: `Options` gains `min_p` and `draft_num_predict`. Then drop them from
    `SERVER_OPTIONS_MISSING_FROM_CLIENT` in `src/request_settings.py`.

  Do it as one upgrade PR.
- Changing `num_ctx` reloads the model on jebel (about 60 s). A request for the
  base model is served by a loaded variant that shares its weights when `num_ctx`
  matches. The server ignores unknown options silently, which is why the harness
  warns about them at load.
- `gh pr checks` can print a `gh event listen` hint before the check rows. The merge
  gate must count only tab-separated rows, or it silently skips the merge:
  `gh pr checks N 2>/dev/null | awk -F'\t' 'NF>=2{n++; if($2!="pass")bad=1} END{exit !(n>0 && !bad)}' && gh pr merge N --squash --delete-branch`,
  then confirm `gh pr view N --json state` says `MERGED`.
- To reach jebel, use a local, uncommitted config: `./yoke --config <file>` with
  `"host": "jebel.local"`. Never commit a jebel address; the shipped
  `yoke.config.json` keeps `localhost`.

## Ollama server: jebel

- `jebel.local:11434`, Ollama 0.40.25, a systemd service with
  `OLLAMA_HOST=0.0.0.0:11434` and `OLLAMA_MAX_LOADED_MODELS=1`. 30 GB RAM, CPU only.
- Models: `qwen3.6:35b-a3b` (22.6 GB) and, built from it on 2026-12-21 with the repo's
  Modelfile (`setup/model_files/qwen3/qwen-3x6_35b_a3b/`),
  **`qwen3.6:35b-a3b_think-code`, the default since then**. The variant has a 32k
  context and Qwen's thinking/coding sampling. Loaded, it takes 23 GB and leaves
  7 GB free.
  - Measured speeds: prompt evaluation runs at about 70 tokens/s cold and about
    580 tokens/s with a warm cache; generation runs at about 4 tokens/s. A full
    32k prompt takes about 8 minutes.
  - The owner downloads models. Don't pull or delete any.
- Before a long run, check that both power limits read `65000000`
  (`cat /sys/class/powercap/intel-rapl:0/constraint_{0,1}_power_limit_uw`), and check
  `free -g`. Never swap jebel.
- `sudo` on jebel needs the owner's password: anything that needs root, the owner runs.
- jebel lost power on 2026-12-21, during a model load. After the owner restarted
  it, the boot service had set both power limits back to 65 W. After any outage,
  check them before running anything. `jebel.local` can fail to resolve for a
  moment just after boot; retry.
