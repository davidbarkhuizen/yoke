"""While a cold chat request runs, poll /api/ps every 2 s: is the model listed during its load?

Usage: python tools/probe_ps_during_load.py [http://host:11434] [model]
Run it with the model unloaded; the cost is one model load.
"""
import json, sys, threading, time, urllib.request

HOST = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:11434"
MODEL = sys.argv[2] if len(sys.argv) > 2 else "qwen3.6:35b-a3b_think-code"
t0 = time.time()
first_byte = {}

def chat():
    body = {"model": MODEL, "messages": [{"role": "user", "content": "Reply with one word: hello"}],
            "stream": True, "think": False, "options": {"num_predict": 5}}
    req = urllib.request.Request(f"{HOST}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        r.readline()
        first_byte["t"] = time.time() - t0
        for _ in r:
            pass
        first_byte["done"] = time.time() - t0

threading.Thread(target=chat, daemon=True).start()
last = None
while "done" not in first_byte and time.time() - t0 < 400:
    with urllib.request.urlopen(f"{HOST}/api/ps", timeout=10) as r:
        models = json.load(r)["models"]
    state = [(m["name"], m.get("size"), m.get("size_vram"), m.get("context_length"), m.get("expires_at")) for m in models]
    if state != last:
        print(f"{time.time()-t0:6.1f}s ps: {state}", flush=True)
        last = state
    time.sleep(2)
print(f"first byte at {first_byte.get('t', 0):.1f}s, done at {first_byte.get('done', 0):.1f}s")
