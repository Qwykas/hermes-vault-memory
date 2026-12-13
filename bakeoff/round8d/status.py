import collections
import json
import os
import time
from pathlib import Path

R = Path(os.environ["R8D"])
led = [json.loads(x) for x in open(R / "results/full_ingest.jsonl")] if (R / "results/full_ingest.jsonl").exists() else []
print(time.strftime("%H:%M"), "done", len(led) + 5, "/500", "fails", sum(r["fails"] for r in led),
      "by type", dict(collections.Counter(r["type"] for r in led)))
if led:
    print("last balance before", led[-1]["balance_before_cents"])
f = open(R / "logs/inbound.jsonl", "rb")
f.seek(max(0, os.path.getsize(R / "logs/inbound.jsonl") - 400000))
L = []
for x in f.read().decode(errors="ignore").splitlines()[1:]:
    try:
        L.append(json.loads(x))
    except ValueError:
        pass
r = [x for x in L if x["t"] > time.time() - 60]
print("last 60s", len(r), dict(collections.Counter(x["status"] for x in r)))
print(open(R / "logs/full_ingest.log").read().splitlines()[-2:])
for p in ("STOP", "HIT_402"):
    if (R / "results" / p).exists():
        print("FLAG", p)
