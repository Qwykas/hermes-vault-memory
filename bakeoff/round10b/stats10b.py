"""Round 10b statistics: arm E vs control A, round 10's frozen statistics and success rule unchanged.

  python -I stats10b.py --seed 6 [--runs 1,2,3,4,5]  -> results/summary_10b.json, results/per_question_means_10b.json

Uses round 10's stats.labels / per_q / boot_ci / run_acc (10,000 resamples, seed passed explicitly). Verdict as
round 10: "works" only if the Haiku knowledge-update paired 95% CI is above 0 AND the guard paired CI upper bound
>= 0 AND the guard mean difference >= -max(2.0, 2 x control's run-to-run SD of guard accuracy).
Routing accuracy: STATE counts as correct on knowledge-update questions, HISTORY on every other LME type.
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round10"))
import common10 as c  # noqa: E402
import stats as s10  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--runs", default="1,2,3,4,5")
    a = ap.parse_args()
    runs = [int(x) for x in a.runs.split(",")]
    sets = {"knowledge_update": c.ku_ids(), "guard": c.guard_ids()}
    ctx = {r["question_id"]: r for r in c.jsonl(c.RES / "ctx" / "E.jsonl")}
    out = {"seed": a.seed, "runs": runs, "n_boot": s10.N_BOOT, "sets": {k: len(v) for k, v in sets.items()},
           "routing": {}, "arms": {}, "diffs": {}, "diffs_changed_only": {}, "verdict": {}}
    for sname, qs in sets.items():
        lab = Counter(ctx[q]["label"] for q in qs)
        right = sum((ctx[q]["label"] == "STATE") == (c.data()[q]["question_type"] == "knowledge-update") for q in qs)
        by_type = {}
        for q in qs:
            t = c.data()[q]["question_type"]
            by_type.setdefault(t, Counter())[ctx[q]["label"]] += 1
        out["routing"][sname] = {"STATE": lab["STATE"], "HISTORY": lab["HISTORY"], "routing_correct": right,
                                 "by_lme_type": {t: dict(v) for t, v in sorted(by_type.items())},
                                 "changed_contexts": sum(not ctx[q]["same_as_A"] for q in qs),
                                 "fallback": sum(ctx[q]["fallback"] for q in qs),
                                 "dropped_hits_mean_state": round(statistics.mean(
                                     [ctx[q]["dropped_hits"] for q in qs if ctx[q]["label"] == "STATE"] or [0]), 1)}
    pqm = {}
    for judge in ("haiku", "gpt"):
        lab = {arm: s10.labels(arm, judge, runs) for arm in ("A", "E")}
        for sname, qs in sets.items():
            for arm in ("A", "E"):
                m = s10.per_q(lab[arm], qs, runs)
                pqm.setdefault(judge, {}).setdefault(sname, {})[arm] = m
                vals = list(m.values())
                per_run = [s10.run_acc(lab[arm], qs, r) for r in runs]
                out["arms"].setdefault(judge, {}).setdefault(sname, {})[arm] = {
                    "n": len(vals), "acc": round(100 * statistics.mean(vals), 1), "ci95": s10.boot_ci(vals, a.seed),
                    "per_run": [round(x, 1) for x in per_run], "run_sd": round(statistics.stdev(per_run), 2)}
            base, m = pqm[judge][sname]["A"], pqm[judge][sname]["E"]
            common = sorted(set(m) & set(base))
            d = [m[q] - base[q] for q in common]
            out["diffs"].setdefault(judge, {})[sname] = {
                "n": len(common), "diff": round(100 * statistics.mean(d), 1), "ci95": s10.boot_ci(d, a.seed),
                "better": sum(x > 0 for x in d), "worse": sum(x < 0 for x in d)}
            ch = [m[q] - base[q] for q in common if not ctx[q]["same_as_A"]]
            if ch:
                out["diffs_changed_only"].setdefault(judge, {})[sname] = {
                    "n": len(ch), "diff": round(100 * statistics.mean(ch), 1), "ci95": s10.boot_ci(ch, a.seed),
                    "better": sum(x > 0 for x in ch), "worse": sum(x < 0 for x in ch)}
    h = out["diffs"]["haiku"]
    ku, gd = h["knowledge_update"], h["guard"]
    sd = out["arms"]["haiku"]["guard"]["A"]["run_sd"] or 0.0
    thr = -max(2.0, 2 * sd)
    ku_ok = ku["ci95"][0] > 0
    guard_ok = gd["ci95"][1] >= 0 and gd["diff"] >= thr
    robust = out["diffs"]["gpt"]["knowledge_update"]["ci95"][0] > 0
    if ku_ok and guard_ok:
        v = "works" + ("" if robust else " (not robust to the judge)")
    elif ku_ok:
        v = "KU gain but guard drop: harm"
    elif ku["ci95"][1] < 0:
        v = "harm"
    elif not guard_ok:
        v = "no effect on KU, guard drop: harm"
    else:
        v = "no effect"
    out["verdict"]["E"] = {"verdict": v, "ku_ci_excludes_0": ku_ok, "guard_ok": guard_ok,
                           "guard_threshold": round(thr, 2), "gpt_ku_ci_excludes_0": robust}
    (c.RES / "summary_10b.json").write_text(json.dumps(out, indent=1))
    (c.RES / "per_question_means_10b.json").write_text(json.dumps(pqm, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
