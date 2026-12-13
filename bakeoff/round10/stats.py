"""Round 10 statistics (frozen in DESIGN.md before scoring).

  python -I stats.py --seed 6 [--runs 1,2,3]  -> results/summary.json, results/per_question_means.json

Per question: the mean judge label over the reader runs both arms share. Accuracy = mean over questions (x100).
CIs: bootstrap over questions, 10,000 resamples; paired bootstrap for arm minus control on the same questions.
Verdict per arm (pre-registered): "works" only if, under the Haiku judge, the knowledge-update paired 95% CI is above
0 AND the guard set shows no drop beyond noise (guard paired CI upper bound >= 0 and guard mean difference >=
-max(2.0, 2 x control's run-to-run SD of guard accuracy)). The GPT judge is reported beside it; if the GPT judge's
knowledge-update CI includes 0 the verdict is flagged "not robust to the judge".
"""
import argparse
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common10 as c  # noqa: E402

N_BOOT = 10000


def labels(arm, judge, runs):
    out = {}
    for r in runs:
        p = c.RES / f"judge_{judge}" / f"{arm}_r{r}.jsonl"
        for x in c.jsonl(p):
            if x["judge_raw"].startswith("ERROR"):
                continue
            out.setdefault(x["question_id"], {})[r] = 1.0 if x["label"] else 0.0
    return out


def per_q(lab, qs, runs):
    return {q: statistics.mean(lab[q][r] for r in runs) for q in qs if q in lab and all(r in lab[q] for r in runs)}


def boot_ci(vals, seed):
    rng = random.Random(seed)
    n = len(vals)
    ms = sorted(statistics.mean(vals[rng.randrange(n)] for _ in range(n)) for _ in range(N_BOOT))
    return [round(100 * ms[int(0.025 * N_BOOT)], 1), round(100 * ms[int(0.975 * N_BOOT) - 1], 1)]


def run_acc(lab, qs, r):
    v = [lab[q][r] for q in qs if q in lab and r in lab[q]]
    return 100 * statistics.mean(v) if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--runs", default="1,2,3")
    a = ap.parse_args()
    runs = [int(x) for x in a.runs.split(",")]
    sets = {"knowledge_update": c.ku_ids(), "guard": c.guard_ids()}
    summary = {"seed": a.seed, "runs": runs, "n_boot": N_BOOT, "sets": {k: len(v) for k, v in sets.items()},
               "arms": {}, "diffs": {}, "verdict": {}}
    pqm = {}
    for judge in ("haiku", "gpt"):
        lab = {arm: labels(arm, judge, runs) for arm in ("A", "B", "C", "D")}
        for sname, qs in sets.items():
            for arm in ("A", "B", "C", "D"):
                if arm == "D" and sname == "guard":
                    continue
                m = per_q(lab[arm], qs, runs)
                if not m:
                    continue
                pqm.setdefault(judge, {}).setdefault(sname, {})[arm] = m
                vals = list(m.values())
                per_run = [run_acc(lab[arm], qs, r) for r in runs]
                summary["arms"].setdefault(judge, {}).setdefault(sname, {})[arm] = {
                    "n": len(vals), "acc": round(100 * statistics.mean(vals), 1), "ci95": boot_ci(vals, a.seed),
                    "per_run": [round(x, 1) if x is not None else None for x in per_run],
                    "run_sd": round(statistics.stdev([x for x in per_run if x is not None]), 2)
                    if len([x for x in per_run if x is not None]) > 1 else None}
            base = pqm.get(judge, {}).get(sname, {}).get("A", {})
            for arm in ("B", "C", "D"):
                m = pqm.get(judge, {}).get(sname, {}).get(arm)
                if not m or not base:
                    continue
                common = sorted(set(m) & set(base))
                d = [m[q] - base[q] for q in common]
                summary["diffs"].setdefault(judge, {}).setdefault(sname, {})[arm] = {
                    "n": len(common), "diff": round(100 * statistics.mean(d), 1), "ci95": boot_ci(d, a.seed),
                    "better": sum(x > 0 for x in d), "worse": sum(x < 0 for x in d)}
    for arm in ("B", "C", "D"):
        h = summary["diffs"].get("haiku", {})
        ku = h.get("knowledge_update", {}).get(arm)
        gd = h.get("guard", {}).get(arm)
        if not ku:
            continue
        sd = summary["arms"]["haiku"]["guard"]["A"]["run_sd"] or 0.0
        thr = -max(2.0, 2 * sd)
        ku_ok = ku["ci95"][0] > 0
        guard_ok = None if gd is None else (gd["ci95"][1] >= 0 and gd["diff"] >= thr)
        g = summary["diffs"].get("gpt", {}).get("knowledge_update", {}).get(arm)
        robust = None if g is None else g["ci95"][0] > 0
        if arm == "D":
            v = "ceiling (KU only)" if ku_ok else "no effect even with gold rows"
        elif ku_ok and guard_ok:
            v = "works" + ("" if robust else " (not robust to the judge)")
        elif ku_ok and guard_ok is False:
            v = "KU gain but guard drop: harm"
        elif ku["ci95"][1] < 0:
            v = "harm"
        else:
            v = "no effect"
        summary["verdict"][arm] = {"verdict": v, "ku_ci_excludes_0": ku_ok, "guard_ok": guard_ok,
                                   "guard_threshold": round(thr, 2), "gpt_ku_ci_excludes_0": robust}
    (c.RES / "summary.json").write_text(json.dumps(summary, indent=1))
    (c.RES / "per_question_means.json").write_text(json.dumps(pqm, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
