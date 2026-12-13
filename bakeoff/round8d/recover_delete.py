"""Round 8d recovery (owner-approved 2026-12-12 ~20:30 ET): delete ONLY r8d-q451..r8d-q456.

Vendor confirmed all 36 unknown writes were rejected before anything was written, and that
deleting a store clears its idempotency keys. Steps: list stores, confirm the six exist,
snapshot stats as a receipt, DELETE each one, then verify they are gone. Nothing else is touched.

  python3 -I src/recover_delete.py          # dry run: list + snapshot only
  python3 -I src/recover_delete.py --apply  # also delete the six and verify
"""
import os
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import wos_client as w  # noqa: E402

R = Path(os.environ["R8D"])
TARGET = [f"r8d-q{i:03d}" for i in range(451, 457)]
PROTECT = "r8d-q457"
apply = "--apply" in sys.argv
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

smap = json.load(open(R / "results/full_stores.json"))
inv = {v: k for k, v in smap.items()}
# This key is not admin: GET /collections answers {count: 0, admin_only}, and usage.stores is empty.
# Existence is therefore checked per store with /stats (an unknown store is a 404 per the docs).


def stats(t):
    try:
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": t}, tag="recover:stats", retries=1)
        return st
    except w.WosError as ex:
        if ex.status == 404:
            return None
        raise


assert PROTECT not in TARGET
receipt = {"stamp_utc": stamp, "apply": apply, "listing": "collections endpoint admin_only; per-store /stats used",
           "targets": {}}
for t in TARGET + [PROTECT]:
    receipt["targets"][t] = {"question_id": inv.get(t), "stats_before": stats(t)}
missing = [t for t in TARGET if receipt["targets"][t]["stats_before"] is None]
assert not missing, f"targets missing: {missing}"
u0, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="usage", retries=2)
receipt["balance_before_cents"] = u0["balance_cents"]
print(json.dumps(receipt, indent=1))
if apply:
    for t in TARGET:
        r, _, _ = w.call("DELETE", "/api/v1/memory/collection", {"user_id": t}, tag=f"recover:delete:{t}", retries=1)
        receipt["targets"][t]["delete_response"] = r
        time.sleep(1)
    time.sleep(5)
    after = {t: stats(t) for t in TARGET + [PROTECT]}
    receipt["after"] = {"stats_after": after, "targets_still_present": [t for t in TARGET if after[t] is not None],
                        "q457_stats_unchanged": after[PROTECT] == receipt["targets"][PROTECT]["stats_before"]}
    u1, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="usage", retries=2)
    receipt["balance_after_cents"] = u1["balance_cents"]
    print(json.dumps(receipt["after"], indent=1))
out = R / f"results/RECOVERY_DELETE_{stamp}{'' if apply else '_dryrun'}.json"
out.write_text(json.dumps(receipt, indent=1) + "\n")
print("receipt", out)
