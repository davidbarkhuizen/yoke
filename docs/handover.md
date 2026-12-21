# Handover

The current state only, for the next session. Rewrite this file rather than adding to
it. Last written 2026-12-21.

## State

- **The code-review workplan is finished.** Every stage, S0–S8, is merged (#10–#18).
  [`code-review-2026-12-21-workplan.md`](code-review-2026-12-21-workplan.md) has
  two coverage tables that give, for every finding and plan item, the PR that closed
  it and the test that covers it. The live smoke test on jebel passed; its transcript
  is in #18.
- CI (GitHub Actions, Python 3.10 and 3.14) runs on every PR. Merge only when every
  check passes.
- There are no open branches or PRs.
- **`./yoke clean` (O3)** was not answered, so S7 made it a cache cleanup, with no
  `sudo` and no `touch`. If the timestamp reset was deliberate, it comes back under
  its own name.

## Seen in the smoke test, not fixed (outside the plan)

1. **Tasks ran out of context** on the base model: `! summarise-code yoke` filled
   Ollama's default 4,096-token context with thinking (`done_reason: "length"`), so
   no `output.md` was written. The default model is now the 32k variant (see jebel,
   below). Setting `num_ctx` and `think` per request from config is still
   specification objective 1's unbuilt part (W14).
2. `ps` with no model loaded prints nothing at all; a line such as
   `no models loaded` would be clearer.
3. At 80 columns, `ps`'s table cuts its cell text short (`qwen3.6:3…`).

None of these is started. Ask the owner before planning them.

## Facts to keep in mind

- Pins: `ollama` 0.6.5, `httpx` 0.29.0. The fake client (`tests/fakes.py`) copies their
  failure modes; recheck them if a pin moves.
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
