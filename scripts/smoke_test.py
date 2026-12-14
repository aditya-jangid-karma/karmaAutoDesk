#!/usr/bin/env python3
"""Check that a running karmaAutoDesk works end to end, using the built-in demo model.

    python scripts/smoke_test.py http://localhost:8080 admin@example.com 'your-password' [count]

It signs in, runs one task and watches its live output, runs a batch of `count`
tasks (default 100), and exports the batch to CSV. No AI provider is called.
"""
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.request

base, email, password = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
count = int(sys.argv[4]) if len(sys.argv) > 4 else 100
token = None


def call(method, path, body=None, raw=False):
    req = urllib.request.Request(base + "/api" + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = None
    if body is not None:
        req.add_header("Content-Type", "application/json")
        data = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(req, data=data, timeout=60) as r:
            payload = r.read()
            return payload.decode() if raw else json.loads(payload)
    except urllib.error.HTTPError as e:
        sys.exit(f"FAIL {method} {path}: {e.code} {e.read().decode()[:300]}")


def step(msg):
    print(f"- {msg}", flush=True)


token = call("POST", "/auth/login", {"email": email, "password": password})["access_token"]
step("signed in")

models = {m["key"]: m for m in call("GET", "/models")}
if not models.get("demo", {}).get("available"):
    sys.exit("FAIL the demo model is off. Set ENABLE_DEMO_MODEL=true to run this check.")

# One task, watching the live stream
task = call("POST", "/tasks", {"prompt": "Say hello to the ledger.", "model": "demo"})
req = urllib.request.Request(f"{base}/api/tasks/{task['id']}/stream", headers={"Authorization": f"Bearer {token}"})
tokens, final = 0, None
with urllib.request.urlopen(req, timeout=60) as r:
    for line in r:
        line = line.decode().strip()
        if line.startswith("data: "):
            ev = json.loads(line[6:])
            if ev["t"] == "token":
                tokens += 1
            else:
                final = ev["t"]
                break
assert final == "done" and tokens > 3, f"stream ended with {final!r} after {tokens} tokens"
done = call("GET", f"/tasks/{task['id']}")
assert done["status"] == "done" and "Demo reply" in done["result"], done
step(f"single task done, {tokens} live chunks received")

# A batch
started = time.time()
batch = call("POST", "/tasks/bulk", {"title_prefix": "Smoke", "model": "demo",
                                      "prompts": [f"Row {i}" for i in range(1, count + 1)]})
step(f"queued {batch['created']} tasks")
while True:
    page = call("GET", f"/tasks?batch_id={batch['batch_id']}&status=done&limit=1")
    if page["total"] >= count:
        break
    if time.time() - started > 600:
        sys.exit(f"FAIL only {page['total']} of {count} finished in 10 minutes")
    time.sleep(1)
step(f"all {count} finished in {time.time() - started:.1f}s")

rows = list(csv.reader(io.StringIO(call("GET", f"/tasks/export.csv?batch_id={batch['batch_id']}", raw=True).lstrip("﻿"))))
assert len(rows) == count + 1, f"CSV has {len(rows) - 1} rows, expected {count}"
step(f"CSV export has {count} rows")
print("OK")
