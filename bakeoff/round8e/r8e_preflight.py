"""Round 8e preflight (read-only): balance, /stats for all 500 restored r8d stores, counts vs the 8d ledger.

  python3 -I src/r8e_preflight.py

Expected total_memories per store = the 8d ledger's last fails==0 row (full_ingest.jsonl, pilot_ingest.jsonl).
Writes results/r8e/PREFLIGHT_<stamp>.json. No writes to WOS.
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "round8d"))  # round 8d modules, unchanged
import wos_client as w  # noqa: E402

R = Path(os.environ["R8D"])
OUT = R / "results/r8e"
OUT.mkdir(parents=True, exist_ok=True)
smap = json.load(open(R / "results/full_stores.json"))
exp = {}
for f in ("pilot_ingest.jsonl", "full_ingest.jsonl"):
    for line in open(R / "results" / f):
        if line.strip():
            r = json.loads(line)
            if r["fails"] == 0:
                exp[r["store"]] = r["stats"]["total_memories"]
stores = sorted(set(smap.values()))
assert len(stores) == 500


def stats(t):
    try:
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": t}, tag="r8e:preflight:stats", retries=3)
        return st
    except w.WosError as ex:
        if ex.status == 404:
            return None
        raise


u0, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
with ThreadPoolExecutor(4) as ex:
    got = dict(zip(stores, ex.map(stats, stores)))
u1, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="r8e:usage", retries=2)
missing = [s for s in stores if got[s] is None]
no_ledger = [s for s in stores if s not in exp]
diff = {s: {"ledger": exp.get(s), "now": got[s]["total_memories"]} for s in stores
        if got[s] is not None and got[s].get("total_memories") != exp.get(s)}
rec = {"stamp_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
       "balance_before_cents": u0["balance_cents"], "balance_after_cents": u1["balance_cents"],
       "present": 500 - len(missing), "missing": missing, "no_ledger_row": no_ledger,
       "count_mismatch": diff, "n_exact_match": 500 - len(missing) - len(diff),
       "sum_ledger": sum(exp.get(s, 0) for s in stores),
       "sum_now": sum((got[s] or {}).get("total_memories", 0) for s in stores),
       "per_store": {s: got[s] for s in stores}}
p = OUT / f"PREFLIGHT_{rec['stamp_utc']}.json"
p.write_text(json.dumps(rec, indent=1) + "\n")
print(json.dumps({k: v for k, v in rec.items() if k != "per_store" and k != "count_mismatch"}, indent=1))
print("mismatches", len(diff), list(diff.items())[:15])
print("receipt", p)
