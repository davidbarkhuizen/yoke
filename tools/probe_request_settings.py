"""R0 probes: how an Ollama server treats num_ctx, think and options in a chat request.

Usage: python tools/probe_request_settings.py override|think|options [http://host:11434]
Each probe sends a one-line prompt; the cost is mostly model loads.
"""
import json, subprocess, sys, time, urllib.request

HOST = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:11434"
BASE, VARIANT = "qwen3.6:35b-a3b", "qwen3.6:35b-a3b_think-code"

def chat(model, think=None, options=None, prompt="Reply with the single word: ok"):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False,
            "options": {"num_predict": 200, **(options or {})}}
    if think is not None:
        body["think"] = think
    req = urllib.request.Request(f"{HOST}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            data = json.load(r); status = r.status
    except urllib.error.HTTPError as e:
        data = {"error": e.read().decode()}; status = e.code
    return status, data, time.time() - t0

def ps():
    with urllib.request.urlopen(f"{HOST}/api/ps") as r:
        return [(m["name"], m.get("context_length")) for m in json.load(r)["models"]]

def report(label, model, **kw):
    status, data, secs = chat(model, **kw)
    msg = data.get("message", {})
    print(json.dumps({
        "probe": label, "status": status, "seconds": round(secs, 1),
        "load_s": round((data.get("load_duration") or 0) / 1e9, 1),
        "thinking_chars": len(msg.get("thinking") or ""), "content": (msg.get("content") or "")[:60],
        "done_reason": data.get("done_reason"), "error": data.get("error"), "ps": ps(),
    }), flush=True)

which = sys.argv[1]
if which == "override":
    report("variant, no num_ctx (Modelfile 32768)", VARIANT, think=False)
    report("variant, num_ctx 8192 in request", VARIANT, think=False, options={"num_ctx": 8192})
    report("variant, num_ctx 8192 again (no change)", VARIANT, think=False, options={"num_ctx": 8192})
elif which == "think":
    report("base, think omitted", BASE, options={"num_ctx": 8192})
    report("base, think true", BASE, think=True, options={"num_ctx": 8192})
    report("base, think false", BASE, think=False, options={"num_ctx": 8192})
    report('base, think "high"', BASE, think="high", options={"num_ctx": 8192})
elif which == "options":
    report("base, min_p 0.05", BASE, think=False, options={"num_ctx": 8192, "min_p": 0.05})
    report("base, unknown option", BASE, think=False, options={"num_ctx": 8192, "no_such_option": 1})
    report("base, num_ctx wrong type", BASE, think=False, options={"num_ctx": "big"})
