"""Round 8d full scoring: per arm and per LME question type, evidence-in-context, context size, latency, cost.
Paired bootstrap (seed 6) of each WOS arm against the same-run vault control on the questions both answered.
Writes results/full/summary.json and results/full/grades_by_question.json.
"""
import os
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from read_judge import blocks  # noqa: E402

R = Path(os.environ["R8D"])
RES = R / "results/full"
DATA = json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))
D = {e["question_id"]: e for e in DATA}
ARMS = ["search_default", "search_verify3", "recall_default", "vendor_settings", "vault_control"]
TYPES = ["single-session-user", "single-session-assistant", "single-session-preference", "multi-session",
         "knowledge-update", "temporal-reasoning"]


def jl(p):
    return [json.loads(x) for x in open(p)] if Path(p).exists() else []


def evidence_hit(qid, raw, arm):
    gold = [t["content"] for s in D[qid]["haystack_sessions"] for t in s if t.get("has_answer")]
    if not gold:
        return None
    texts = [(m if isinstance(m, str) else m.get("content", "")).replace("[before] ", "").replace("[after] ", "").strip()
             for m in blocks(arm, raw)]
    texts = [t for t in texts if len(t) >= 20]
    return any(t[:200] in g for t in texts for g in gold)


def boot(diffs, n=10000, seed=6):
    rng = random.Random(seed)
    k = len(diffs)
    ms = sorted(sum(diffs[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return [round(100 * ms[int(0.025 * n)], 1), round(100 * ms[int(0.975 * n)], 1)]


labels = {a: {r["question_id"]: r["label"] for r in jl(RES / f"eval_{a}.jsonl") if not r["judge_raw"].startswith("ERROR")}
          for a in ARMS}
# vendor_settings sends exactly the search_verify3 request and uses the same fixed reader, so it shares that arm's
# reads and grades rather than paying for a second identical sample.
if not labels["vendor_settings"]:
    labels["vendor_settings"] = dict(labels["search_verify3"])
ret = {a: {r["question_id"]: r for r in jl(RES / f"ret_{a}.jsonl")} for a in ARMS[:3]}
ret["vendor_settings"] = ret["search_verify3"]
hyp = {a: {r["question_id"]: r for r in jl(RES / f"hyp_{a}.jsonl")} for a in ARMS}
if not hyp["vendor_settings"]:
    hyp["vendor_settings"] = hyp["search_verify3"]
summ = {}
for a in ARMS:
    L = labels[a]
    if not L:
        continue
    s = {"n": len(L), "accuracy": round(100 * sum(L.values()) / len(L), 1), "by_type": {}}
    for t in TYPES:
        qs = [q for q in L if D[q]["question_type"] == t]
        if qs:
            s["by_type"][t] = [round(100 * sum(L[q] for q in qs) / len(qs), 1), len(qs)]
    abs_q = [q for q in L if "_abs" in q]
    s["abstention"] = [round(100 * sum(L[q] for q in abs_q) / len(abs_q), 1), len(abs_q)] if abs_q else None
    s["mean_ctx_chars"] = round(sum(hyp[a][q]["ctx_chars"] for q in L if q in hyp[a]) / len(L))
    if a in ret:
        src = "search_verify3" if a == "vendor_settings" else a
        ev = [evidence_hit(q, ret[a][q]["raw"], src) for q in L if q in ret[a]]
        ev = [x for x in ev if x is not None]
        s["evidence_in_ctx"] = round(100 * sum(ev) / len(ev), 1)
        lat = sorted(ret[a][q]["secs"] for q in L if q in ret[a])
        s["latency_p50_s"], s["latency_p95_s"] = lat[len(lat) // 2], lat[int(0.95 * len(lat))]
        s["mean_memories"] = round(sum(len(blocks(src, ret[a][q]["raw"])) for q in L) / len(L), 1)
        if src.startswith("search"):
            s["verify_used_mean"] = round(sum((ret[a][q]["raw"].get("verify_used") or 0) for q in L) / len(L), 2)
    common = [q for q in L if q in labels["vault_control"]]
    if a != "vault_control" and common:
        diffs = [int(L[q]) - int(labels["vault_control"][q]) for q in common]
        s["vs_vault_same_questions"] = {"n": len(common), "diff_pts": round(100 * sum(diffs) / len(diffs), 1),
                                        "ci95": boot(diffs)}
    summ[a] = s
costs = jl(RES / "ret_costs.jsonl")
json.dump({"summary": summ, "retrieval_costs": costs}, open(RES / "summary.json", "w"), indent=1)
grades = {q: {a: labels[a].get(q) for a in ARMS} | {"question_type": D[q]["question_type"]} for q in D}
json.dump(grades, open(RES / "grades_by_question.json", "w"), indent=0)
print(json.dumps(summ, indent=1))
