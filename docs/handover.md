# Handover

The current state only, for the next session. Rewrite this file rather than adding to
it. Last written 2026-12-21.

## The work

Fix every issue in the code review, stage by stage:
[`code-review-2026-12-21.md`](code-review-2026-12-21.md) (findings) and
[`code-review-2026-12-21-workplan.md`](code-review-2026-12-21-workplan.md) (the plan:
W1–W18, S0–S8). The workplan's two coverage tables now give, for every item, the PR
that closed it and the test that covers it.

## State

- **S0–S7 merged** (#10–#17). CI (GitHub Actions, Python 3.10 and 3.14) runs on every
  PR; merge only when every check passes.
- **S8 is open as draft PR #18** (branch `s8-close`), with the dead code, `ASSISTANT`,
  the specification's status lines, the coverage tables, and a fix found in the
  dry run (`call-tool` showed a result twice). CI passes. **It waits only for the live
  smoke test on jebel**, whose transcript goes into the PR description; then mark it
  ready and squash-merge. That ends the plan.
- **O3 (`./yoke clean`)** was not answered, so S7 made it a cache cleanup (no `sudo`,
  no `touch`). If the owner wanted the timestamp reset, it comes back under its own name.

## The smoke test (S8)

- Model: `qwen3.6:35b-a3b`. At 13:25 on 2026-12-21 the owner's `ollama pull` on jebel
  had about 8 of 24 GB (4 MB/s). Check with `ssh jebel ollama list`. Don't pull or
  delete models: the owner does.
- Before running, check that jebel's limits read `65000000` twice
  (`cat /sys/class/powercap/intel-rapl:0/constraint_{0,1}_power_limit_uw`; stop and tell
  the owner if not) and that `free -g` leaves room for 24 GB. Never swap jebel.
- Scripts in the session scratchpad (gone after a reboot; easy to rewrite):
  - `ptycheck/smoke.py REPO CONFIG OUT` drives `./yoke --config CONFIG` in a
    pseudo-terminal. It runs `list-models`, `ps`, `? what day of the week is it?`,
    `call-tool divide {"dividend": 1, "divisor": 0}`, `! summarise-code yoke`, Ctrl-C
    mid-stream, Ctrl-C at the prompt, `list-tools` and Ctrl-D, and waits for the prompt
    after each.
  - `jebel.config.json` is a local, uncommitted config naming `jebel.local:11434`.
    Never commit a jebel address: the shipped `yoke.config.json` keeps `localhost`.
- `user/task/yoke/files/markdown/` holds copies of `render.py` and `parse.py`
  (gitignored) so `summarise-code yoke` has something to read.
- After the run:
  - check the run folders (`user/query/`, `user/task/yoke/generated/`), the log
    (`log/YYYYMMDD.log`) and any extracted files
  - check the `list-models` / `ps` sizes against `ollama list` / `ollama ps` on jebel
    (S5 left this to S8)
  - run `? hi` with a config pointing at a closed local port: one
    `cannot reach ollama` line, no stack trace

## Facts to keep in mind

- Pins: `ollama` 0.6.5, `httpx` 0.29.0. The fake client (`tests/fakes.py`) copies their
  failure modes; recheck them if a pin moves.
- `gh pr checks` can print a `gh event listen` hint before the check rows. The merge
  gate must count only tab-separated rows, or it silently skips the merge:
  `gh pr checks N 2>/dev/null | awk -F'\t' 'NF>=2{n++; if($2!="pass")bad=1} END{exit !(n>0 && !bad)}' && gh pr merge N --squash --delete-branch`,
  then confirm `gh pr view N --json state` says `MERGED`.

## Ollama server: jebel

- `jebel.local:11434`, Ollama 0.40.25, a systemd service with
  `OLLAMA_HOST=0.0.0.0:11434` and `OLLAMA_MAX_LOADED_MODELS=1`. 30 GB RAM, CPU only.
- Power limits 65/65 W, restored at boot by `indrajala-benchmark-setup.service`.
- `sudo` on jebel needs the owner's password: anything that needs root, the owner runs.
