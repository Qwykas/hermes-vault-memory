"""Round 8e end of run (round 8d delete_all.py plus a 200/min request bucket, after a 429 on the unthrottled
before-snapshot): delete every r8d WOS store (r8d-q001..r8d-q500). The account is not touched.

  python3 -I src/delete_all.py          # dry run: per-store /stats snapshot only
  python3 -I src/delete_all.py --apply  # delete each store, then verify every one answers 404

Writes results/DELETE_ALL_<stamp>[_dryrun].json as the receipt.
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

BK = Bucket(200)

R = Path(os.environ["R8D"])
smap = json.load(open(R / "results/full_stores.json"))
stores = sorted(set(smap.values()))
assert len(stores) == 500 and all(s.startswith("r8d-q") for s in stores)
apply = "--apply" in sys.argv
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def stats(t):
    BK.take()
    try:
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": t}, tag="r8e:final:stats", retries=8)
        return st
    except w.WosError as ex:
        if ex.status == 404:
            return None
        raise


def delete(t):
    BK.take()
    try:
        r, _, _ = w.call("DELETE", "/api/v1/memory/collection", {"user_id": t}, tag=f"r8e:final:delete:{t}", retries=8)
        return {"ok": True, "resp": r}
    except w.WosError as ex:
        return {"ok": False, "status": ex.status, "err": str(ex)[:200]}


u0, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
rec = {"stamp_utc": stamp, "apply": apply, "n_stores": len(stores), "balance_before_cents": u0["balance_cents"]}
with ThreadPoolExecutor(4) as ex:
    before = dict(zip(stores, ex.map(stats, stores)))
rec["present_before"] = sum(v is not None for v in before.values())
print("present before", rec["present_before"], flush=True)
if apply:
    todo = [s for s in stores if before[s] is not None]  # resumable: already-404 stores are skipped
    with ThreadPoolExecutor(3) as ex:
        dels = dict(zip(todo, ex.map(delete, todo)))
    rec["delete_failures"] = {k: v for k, v in dels.items() if not v["ok"]}
    time.sleep(10)
    with ThreadPoolExecutor(4) as ex:
        after = dict(zip(stores, ex.map(stats, stores)))
    rec["still_present_after"] = [k for k, v in after.items() if v is not None]
    u1, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
    rec["balance_after_cents"] = u1["balance_cents"]
    print("delete failures", len(rec["delete_failures"]), "still present", len(rec["still_present_after"]), flush=True)
out = R / f"results/r8e/DELETE_ALL_{stamp}{'' if apply else '_dryrun'}.json"
out.write_text(json.dumps(rec, indent=1) + "\n")
print("receipt", out)
