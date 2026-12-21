# Handover

The current state only, for the next session. Rewrite this file rather than adding to
it. Last written 2026-12-21.

## The work

Fix every issue in the code review, stage by stage, following the workplan:

1. [`code-review-2026-12-21.md`](code-review-2026-12-21.md): the findings (1–34,
   D1–D13, dead code).
2. [`code-review-2026-12-21-workplan.md`](code-review-2026-12-21-workplan.md): the
   plan. **Read it in full before starting.**
   - Decisions W1–W18, settled
   - Stages S0–S8, one PR each
   - Open questions: O1 and O2 answered, O3 open
   - Two coverage tables

   It was revised after an independent review of the plan (#8).

## State

- `main` is at `6aa9d8d` (#8). There are no open branches or PRs, and no code has
  changed yet.
- **Next: S0** (get it running). After it: S1 → S8 in order. Each stage starts with a
  new branch from an up-to-date `main`; stages are never stacked.
- **CI doesn't exist until S0 adds it.** Until then there are no checks to wait for,
  and PRs are squash-merged without them. From S0 on, merge only when every check
  passes.
- There is no `.venv` in the repo. S0 creates one (`./yoke install`, once the shebang
  is fixed, or `python -m venv .venv`). Local Python is 3.14.4. CI will also run 3.10
  (W2); pick pins that install on both.
- Some `__pycache__` folders under `src/` were left by the plan's reviewer. They are
  gitignored and harmless.

## Facts the plan depends on

All checked on 2026-12-21 with `ollama` 0.6.5 and `httpx` 0.29.0. Recheck them if
S0 pins other versions.

- **Connection errors:** `ps()`, `list()` and non-streaming `chat()` raise the
  built-in `ConnectionError`. Streaming `chat()` raises a raw `httpx.ConnectError`
  when the stream is read. The fake client (W1) must do the same.
- `AsyncClient.ps()` is public.
- **Tool schemas:** Ollama builds each one from the function's signature and its
  docstring's `Args:`. `ollama._utils.convert_function_to_tool` shows what the model
  receives (W13).
- The launcher is already executable in git; only its shebang (`#! /env/bin/bash`)
  is wrong.

## Ollama server: jebel

Only the live smoke test (S8) needs it. S0–S7 test against the fake client.

- `jebel.local:11434`, Ollama 0.40.25, running as a systemd service.
- `OLLAMA_HOST=0.0.0.0:11434` and `OLLAMA_MAX_LOADED_MODELS=1` are set in
  `/etc/systemd/system/ollama.service.d/override.conf`.
- Reachable from pyramidon: `curl http://jebel.local:11434/api/version`.
- **Model:** `qwen3.6:35b-a3b` (24 GB), the default (O2). At 12:50 on 2026-12-21 the
  owner was still downloading it, and `ollama list` was empty. Check with
  `ssh jebel ollama list`.
- **The model choice:** the owner downloads models. Don't pull or delete any.
  `qwen4:35b-a3b` is set aside: at 37 GB it doesn't fit in jebel's 30 GB.
- **Hard limits:** the CPU package power limits must stay at 65/65 W. They read
  65/65 W on 2026-12-21, and `indrajala-benchmark-setup.service` restores them at
  every boot. Check before a live run:
  `cat /sys/class/powercap/intel-rapl:0/constraint_{0,1}_power_limit_uw` must print
  `65000000` twice. If it doesn't, stop and tell the owner.
- **Never swap jebel:** check `free -g` first.
- `sudo` on jebel needs the owner's password. Anything that needs root, the owner runs.
- The smoke test points at jebel through a local config file
  (`./yoke --config <file>`, W17, built in S3). Never commit a jebel address: the
  shipped `yoke.config.json` keeps `localhost` (#3).

## Open

- **O3. What should `./yoke clean` do?** Today it runs `sudo find . -exec touch {} +`.
  If the owner hasn't answered by S7, it becomes a cache cleanup (workplan, O3).
- **S3's Ctrl-C handling (W16)** must also be tried by hand in a real terminal, and
  the result recorded in the PR.
