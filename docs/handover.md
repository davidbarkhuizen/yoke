# Handover

The current state only, for the next session. Rewrite this file rather than adding to
it. Last written 2026-12-21 (second session).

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

## Seen in the smoke test, not fixed (outside the plan)

1. `ps` with no model loaded prints nothing at all; a line such as
   `no models loaded` would be clearer.
2. At 80 columns, `ps`'s table cuts its cell text short (`qwen3.6:3…`).
3. The stats line follows streamed thinking with no newline in between
   (`Final output generation.✅` then the response rule).
4. A task copies `__pycache__/*.pyc` from its `files/` and names each one as
   skipped. That is right, but it's noisy; skipping `__pycache__` folders as `.git`
   is would be quieter.

Planned in [`small-fixes-2026-12-21-workplan.md`](small-fixes-2026-12-21-workplan.md) (#26, N1–N6, U1–U4); go given 2026-12-21. U1 (items 1–2) in #27, U2 (item 3) in #28, U3 (item 4) in #29; U4 (live check) remains.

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
