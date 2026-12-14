"""Round 8e scoring: per arm and per LME question type, evidence-in-context, context size, latency, cost.
Paired bootstrap (10,000 resamples, seed 6) of each new arm against the round 8d same-run vault control and against
the round 8d WOS arms (F vs 8d search verify:3; G vs 8d search default; G2 vs 8d recall default).
Writes results/r8e/summary.json and results/r8e/grades_by_question.json.
"""
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "round8d"))  # round 8d modules, unchanged
from read_judge import blocks, context  # noqa: E402

R = Path(os.environ["R8D"])
RES = R / "results/r8e"
R8D = R / "results/full"
D = {e["question_id"]: e for e in json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))}
# Copied verbatim from round 8d full_score.py (importing it would rerun and rewrite the 8d summary).
TYPES = ["single-session-user", "single-session-assistant", "single-session-preference", "multi-session",
         "knowledge-update", "temporal-reasoning"]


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
NEW = {"search_verify3_expand": "search_verify3", "search_scroll2": "search_default", "recall_scroll2": "recall_default"}
OLD = ["search_verify3", "search_default", "recall_default", "vault_control"]


def jl(p):
    return [json.loads(x) for x in open(p)] if Path(p).exists() else []


def lab(p):
    return {r["question_id"]: r["label"] for r in jl(p) if not r["judge_raw"].startswith("ERROR")}


labels = {a: lab(RES / f"eval_{a}.jsonl") for a in NEW} | {a: lab(R8D / f"eval_{a}.jsonl") for a in OLD}
ret = {a: {r["question_id"]: r for r in jl(RES / f"ret_{a}.jsonl")} for a in NEW}
ret_old = {a: {r["question_id"]: r for r in jl(R8D / f"ret_{a}.jsonl")} for a in OLD[:3]}
hyp = {a: {r["question_id"]: r for r in jl(RES / f"hyp_{a}.jsonl")} for a in NEW}


def paired(L, M, qs=None):
    common = [q for q in (qs or L) if q in L and q in M]
    if not common:
        return None
    d = [int(L[q]) - int(M[q]) for q in common]
    return {"n": len(common), "diff_pts": round(100 * sum(d) / len(d), 1), "ci95": boot(d),
            "gained": sum(x > 0 for x in d), "lost": sum(x < 0 for x in d)}


summ = {}
for a, old in NEW.items():
    L = labels[a]
    if not L:
        continue
    s = {"n": len(L), "accuracy": round(100 * sum(L.values()) / len(L), 1), "by_type": {}}
    for t in TYPES:
        qs = [q for q in L if D[q]["question_type"] == t]
        s["by_type"][t] = [round(100 * sum(L[q] for q in qs) / len(qs), 1), len(qs)]
    abs_q = [q for q in L if "_abs" in q]
    s["abstention"] = [round(100 * sum(L[q] for q in abs_q) / len(abs_q), 1), len(abs_q)]
    s["mean_ctx_chars"] = round(sum(hyp[a][q]["ctx_chars"] for q in L) / len(L))
    s["max_ctx_chars"] = max(hyp[a][q]["ctx_chars"] for q in L)
    ev = [evidence_hit(q, ret[a][q]["raw"], a) for q in L]
    ev = [x for x in ev if x is not None]
    s["evidence_in_ctx"] = round(100 * sum(ev) / len(ev), 1)
    lat = sorted(ret[a][q]["secs"] for q in L)
    s["latency_p50_s"], s["latency_p95_s"] = lat[len(lat) // 2], lat[int(0.95 * len(lat))]
    s["mean_memories"] = round(sum(len(blocks(a, ret[a][q]["raw"])) for q in L) / len(L), 1)
    if a.startswith("search"):
        s["verify_used_mean"] = round(sum((ret[a][q]["raw"].get("verify_used") or 0) for q in L) / len(L), 2)
    s["model_headers"] = sorted({ret[a][q].get("model_header") for q in L})
    # Does the new arm's context actually differ from its round 8d counterpart?
    same = sum(context(a, ret[a][q]["raw"])[0] == context(old, ret_old[old][q]["raw"])[0] for q in L if q in ret_old[old])
    s["ctx_identical_to_8d_counterpart"] = same
    s["vs_vault"] = paired(L, labels["vault_control"])
    s["vs_8d_" + old] = paired(L, labels[old])
    if a == "search_verify3_expand":
        s["vs_8d_search_default"] = paired(L, labels["search_default"])
    s["by_type_vs_vault"] = {t: paired(L, labels["vault_control"], [q for q in L if D[q]["question_type"] == t])
                             for t in TYPES}
    s["by_type_vs_8d_" + old] = {t: paired(L, labels[old], [q for q in L if D[q]["question_type"] == t])
                                 for t in TYPES}
    s["abstention_vs_8d_" + old] = paired(L, labels[old], abs_q)
    summ[a] = s
if "search_scroll2" in summ and "search_verify3_expand" in summ:
    summ["G_minus_F"] = paired(labels["search_scroll2"], labels["search_verify3_expand"])
ref = {a: round(100 * sum(labels[a].values()) / len(labels[a]), 1) for a in OLD}
costs = jl(RES / "ret_costs.jsonl")
json.dump({"summary": summ, "round8d_reference_accuracy": ref, "retrieval_costs": costs},
          open(RES / "summary.json", "w"), indent=1)
grades = {q: {a: labels[a].get(q) for a in list(NEW) + OLD} | {"question_type": D[q]["question_type"]} for q in D}
json.dump(grades, open(RES / "grades_by_question.json", "w"), indent=0)
print(json.dumps({a: {k: v for k, v in s.items() if not k.startswith("by_type")} if isinstance(s, dict) and "n" in s
                  and "accuracy" in s else s for a, s in summ.items()}, indent=1))
print("8d reference", ref)
