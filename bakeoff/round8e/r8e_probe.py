"""Round 8e: one-question probe of the two new request shapes (read-only; shape inspection before the pilot).

  python3 -I src/r8e_probe.py <question_index 0-499>
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "round8d"))  # round 8d modules, unchanged
import wos_client as w  # noqa: E402

R = Path(os.environ["R8D"])
OUT = R / "results/r8e"
DATA = json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))
smap = json.load(open(R / "results/full_stores.json"))
e = DATA[int(sys.argv[1])]
st = smap[e["question_id"]]
probes = {
    "F_search_verify3_expand": ("tablet-2", {"user_id": st, "query": e["question"], "verify": 3, "expand": True}),
    "G_scroll2_search": ("scroll-2", {"user_id": st, "query": e["question"]}),
}
res = {}
for name, (model, body) in probes.items():
    try:
        r, dt, h = w.call("POST", "/api/v1/memory/search", body, model=model, tag=f"r8e:probe:{name}", timeout=180,
                          retries=2)
        res[name] = {"secs": dt, "headers": h, "raw": r}
    except w.WosError as ex:
        res[name] = {"error": ex.status, "body": str(ex.body)[:800]}
(OUT / f"probe_{e['question_id']}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))


def shape(x, d=0):
    if isinstance(x, dict):
        return {k: shape(v, d + 1) for k, v in x.items()} if d < 3 else "dict"
    if isinstance(x, list):
        return [len(x), shape(x[0], d + 1) if x else None]
    return type(x).__name__


for k, v in res.items():
    print(k, json.dumps(shape(v), indent=None)[:1500])
