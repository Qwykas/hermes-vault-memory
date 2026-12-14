"""Round 8e store deletion in passes, after r8e_delete_all.py stalled (vendor deletes took 30-90 s and most answered
502 "did not confirm the deletion ... Retry the same call to finish: repeating it is safe"; contents of stores that
got a 502 were already at 0 memories).

Each pass: /stats on every r8d store still believed present (404 = deleted), then ONE DELETE attempt per listed store
(a single attempt, no in-call retry; 2 workers; 60 requests/min). Repeat until none are listed or the pass limit is hit, sleeping between
passes. Every pass is appended to results/r8e/DELETE_PASSES.jsonl; the final receipt is results/r8e/DELETE_ALL_<stamp>.json.

  python3 -I src/r8e_delete_passes.py [max_passes=12] [sleep_between_s=300]
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "round8d"))  # round 8d modules, unchanged
import wos_client as w  # noqa: E402
from full_ingest import Bucket  # noqa: E402

R = Path(os.environ["R8D"])
OUT = R / "results/r8e"
BK = Bucket(60)
max_passes = int(sys.argv[1]) if len(sys.argv) > 1 else 12
pause = int(sys.argv[2]) if len(sys.argv) > 2 else 300
stores = sorted(set(json.load(open(R / "results/full_stores.json")).values()))


def stats(t):
    BK.take()
    try:
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": t}, tag="r8e:final:stats", retries=8)
        return st.get("total_memories", -1)
    except w.WosError as ex:
        if ex.status == 404:
            return None
        raise


def delete(t):
    BK.take()
    try:
        r, dt, _ = w.call("DELETE", "/api/v1/memory/collection", {"user_id": t}, tag=f"r8e:final:delete:{t}",
                          timeout=180, retries=1)
        return {"ok": True, "secs": round(dt, 1), "resp": r}
    except w.WosError as ex:
        return {"ok": False, "status": ex.status, "err": str(ex)[:160]}
    except Exception as ex:  # noqa: BLE001  (timeout / network: outcome unknown, the next pass re-checks /stats)
        return {"ok": False, "status": "network", "err": repr(ex)[:160]}


stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
u0, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
listed = stores
for p in range(1, max_passes + 1):
    with ThreadPoolExecutor(2) as ex:
        st = dict(zip(listed, ex.map(stats, listed), strict=True))
    listed = [s for s in listed if st[s] is not None]
    rec = {"pass": p, "t": time.time(), "listed": len(listed), "listed_with_memories": sum(1 for s in listed if st[s])}
    if not listed:
        print(json.dumps(rec), flush=True)
        with open(OUT / "DELETE_PASSES.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
        break
    with ThreadPoolExecutor(2) as ex:
        res = dict(zip(listed, ex.map(delete, listed), strict=True))
    rec["delete_ok"] = sum(r["ok"] for r in res.values())
    rec["delete_status"] = {str(k): sum(1 for r in res.values() if not r["ok"] and r["status"] == k)
                            for k in {r.get("status") for r in res.values() if not r["ok"]}}
    print(json.dumps(rec), flush=True)
    with open(OUT / "DELETE_PASSES.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    time.sleep(pause)
with ThreadPoolExecutor(2) as ex:
    after = dict(zip(stores, ex.map(stats, stores), strict=True))
u1, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
receipt = {"stamp_utc": stamp, "apply": True, "method": "passes", "n_stores": len(stores),
           "still_present_after": [s for s in stores if after[s] is not None],
           "still_present_with_memories": {s: after[s] for s in stores if after[s]},
           "balance_before_cents": u0["balance_cents"], "balance_after_cents": u1["balance_cents"],
           "after": {s: after[s] for s in stores}}
out = OUT / f"DELETE_ALL_{stamp}.json"
out.write_text(json.dumps(receipt, indent=1) + "\n")
print("still present", len(receipt["still_present_after"]), "with memories", len(receipt["still_present_with_memories"]),
      "receipt", out, flush=True)
