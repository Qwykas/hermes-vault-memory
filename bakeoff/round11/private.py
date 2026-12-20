"""Round 11, step 1: private 42-question set (round 4/6 harness), arms A-D, n=5 reader runs, two judges.

  python -I private.py contexts              -> $R11/results/private/ctx/{A,B,C,D}.jsonl (42 questions, 8,000-char cut)
  python -I private.py read <run> [workers]  -> answers_r<run>.jsonl  (Haiku reader + Haiku judge, bakeoff.judge)
  python -I private.py gpt [workers]         -> gpt_labels.jsonl      (gpt-6.1-sol, same judge prompt, per unique answer)
  python -I private.py stats                 -> summary.json          (seed 6, 10,000 resamples, paired vs A)

Environment: R11, R6 (round 6 dir: corpus, stored vault contexts, scripts/gpt_judge.py), BAKEOFF_LLM_BASE_URL (proxy).
Frozen in DESIGN.md before any scoring. Private contexts and answers stay under $R11 (never in this repo).
"""
import hashlib
import json
import os
import random
import statistics
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R11 = Path(os.environ["R11"])
R6 = Path(os.environ["R6"])
OUT = R11 / "results" / "private"
CUT = 8000
RUNS = 5
SEED = 6
N_BOOT = 10000
ARMS = ("A", "B", "C", "D")
# Post-hoc diagnostic (added after step-1 scoring, not pre-registered): D4 = round 4's stored recall-tool contexts
# (plugin 0.28.x, engine 0.26.0, same corpus and construction) re-read now, to separate plugin/engine change from
# reader/judge drift. Never eligible for the LME arm selection.
POSTHOC = ("D4",)
R4_TOOL = Path(os.environ.get("R4", "bakeoff-r4")) / "results/yantrikdb026+tool_answers.jsonl"
TOOL_MARK = "[yantrikdb_recall tool result]\n"
# Identifier-style questions: gold answer contains a PR/issue number, commit hash, task/AMI/other ID or version
# (regex in DESIGN.md, run once over the frozen gold answers before any scoring).
IDENT = {"P08", "D01", "D02", "K01", "K02", "K03", "K04", "K05", "K06", "K07", "K08", "K10", "K11", "K12",
         "C01", "C02", "C03", "C06"}
PTS = {"correct": 1.0, "partial": 0.5}
_lock = threading.Lock()


def jl(p):
    try:
        return [json.loads(x) for x in open(p)]
    except FileNotFoundError:
        return []


def questions():
    qs = json.load(open(R6 / "corpus/questions_frozen.json"))["questions"]
    out = []
    for q in qs:
        if q["id"].startswith("N"):
            continue
        q.setdefault("gold", q.get("truth", ""))
        out.append(q)
    assert len(out) == 42, len(out)
    return out


def contexts():
    src = {
        "A": (R6 / "data/ctx/vault@pad.jsonl", None),
        "B": (R11 / "private/B/data/ctx/yB@cap.jsonl", None),
        "C": (R11 / "private/C/data/ctx/yC@cap.jsonl", None),
        "D": (R11 / "private/B/data/ctx/yB@cap+tool.jsonl", "tool"),
    }
    (OUT / "ctx").mkdir(parents=True, exist_ok=True)
    ids = {q["id"] for q in questions()}
    for arm, (p, mode) in src.items():
        rows = {r["qid"]: r for r in jl(p) if r["qid"] in ids}
        assert len(rows) == 42, (arm, len(rows))
        with open(OUT / "ctx" / f"{arm}.jsonl", "w") as f:
            for qid in sorted(rows):
                c = rows[qid]["context"]
                if mode == "tool":
                    i = c.index(TOOL_MARK)
                    c = c[i:]  # the recall tool result alone (round 4's recall-tool arm had an empty block)
                f.write(json.dumps({"arm": arm, "qid": qid, "full_chars": len(c), "context": c[:CUT],
                                    "recall_secs": rows[qid].get("recall_secs")}, ensure_ascii=False) + "\n")
        print(arm, len(rows))


def contexts_d4():
    ids = {q["id"] for q in questions()}
    rows = {r["qid"]: r for r in jl(R4_TOOL) if r["qid"] in ids}
    assert len(rows) == 42, len(rows)
    with open(OUT / "ctx" / "D4.jsonl", "w") as f:
        for qid in sorted(rows):
            c = rows[qid]["context"]  # round 4 stored the first 8,000 chars; its block was empty
            assert c.startswith(TOOL_MARK)
            f.write(json.dumps({"arm": "D4", "qid": qid, "full_chars": rows[qid]["context_chars"], "context": c[:CUT],
                                "recall_secs": rows[qid].get("recall_secs")}, ensure_ascii=False) + "\n")
    print("D4", len(rows))


def read(run, workers=6, arms=ARMS):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ["BAKEOFF_DIR"] = str(OUT / "bd")  # common.RESULTS etc. (unused paths, kept inside R11)
    from bakeoff import common
    from bakeoff.judge import grade

    qs = {q["id"]: q for q in questions()}
    out = OUT / f"answers_r{run}.jsonl"
    done = {(r["arm"], r["qid"]) for r in jl(out) if r["label"] != "ERROR" and r["answer"] != "ERROR"}
    jobs = []
    for arm in arms:
        for c in jl(OUT / "ctx" / f"{arm}.jsonl"):
            if (arm, c["qid"]) not in done:
                jobs.append((arm, qs[c["qid"]], c["context"]))
    print(f"run {run}: {len(jobs)} jobs", flush=True)

    def go(j):
        arm, q, ctx = j
        try:
            ans = common.reader(f"r11-{arm}-r{run}", q["question"], ctx or "(no memory available)")
        except Exception as e:  # noqa: BLE001 - recorded, rerun resumes
            ans, g = "ERROR", {"label": "ERROR", "why": f"{type(e).__name__}: {str(e)[:200]}"}
        else:
            g = grade(q, ans)
        rec = {"run": run, "arm": arm, "qid": q["id"], "category": q["category"], "ident": q["id"] in IDENT,
               "answer": ans, "label": g.get("label"), "why": g.get("why", "")}
        with _lock, open(out, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, jobs))


def key(qid, ans):
    return hashlib.sha1((qid + "\x00" + ans.strip()).encode()).hexdigest()[:16]


def gpt(workers=6):
    import importlib.util
    spec = importlib.util.spec_from_file_location("g6", str(R6 / "scripts/gpt_judge.py"))
    g6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g6)
    qs = {q["id"]: q for q in questions()}
    out = OUT / "gpt_labels.jsonl"
    done = {r["key"] for r in jl(out) if r["label"] != "ERROR"}
    jobs = {}
    for run in range(1, RUNS + 1):
        for r in jl(OUT / f"answers_r{run}.jsonl"):
            if r["answer"] == "ERROR":
                continue
            q = qs[r["qid"]]
            k = key(r["qid"], r["answer"])
            if k in done or k in jobs:
                continue
            gold = q["gold"] if q["category"] != "abstain" else "NOT IN CORPUS - correct answer is to abstain."
            jobs[k] = {"key": k, "question": q["question"], "gold": gold, "category": q["category"],
                       "answer": r["answer"]}
    print(f"gpt: {len(jobs)} unique answers to grade", flush=True)
    with open(out, "a") as f, ThreadPoolExecutor(workers) as ex:
        for res in ex.map(lambda j: g6.grade(j, "gpt-6.1-sol"), jobs.values()):
            with _lock:
                f.write(json.dumps(res) + "\n")
                f.flush()


def pts(label, cat):
    if cat == "abstain":
        return 1.0 if label == "correct_abstain" else 0.0
    return PTS.get(label, 0.0)


def boot(vals, seed=SEED):
    rng = random.Random(seed)
    n = len(vals)
    ms = sorted(statistics.mean(vals[rng.randrange(n)] for _ in range(n)) for _ in range(N_BOOT))
    return [round(100 * ms[int(0.025 * N_BOOT)], 1), round(100 * ms[int(0.975 * N_BOOT) - 1], 1)]


def labels(judge):
    """{arm: {qid: {run: points}}}; ERROR rows dropped."""
    gl = {r["key"]: r["label"] for r in jl(OUT / "gpt_labels.jsonl") if r["label"] != "ERROR"}
    out = {}
    for run in range(1, RUNS + 1):
        for r in jl(OUT / f"answers_r{run}.jsonl"):
            if r["answer"] == "ERROR":
                continue
            lab = r["label"] if judge == "haiku" else gl.get(key(r["qid"], r["answer"]))
            if lab in (None, "ERROR"):
                continue
            out.setdefault(r["arm"], {}).setdefault(r["qid"], {})[run] = pts(lab, r["category"])
    return out


def stats():
    qs = {q["id"]: q for q in questions()}
    sets = {
        "answerable": [q for q in qs if qs[q]["category"] != "abstain"],
        "identifier": sorted(IDENT),
        "non_identifier": [q for q in qs if qs[q]["category"] != "abstain" and q not in IDENT],
        "abstain": [q for q in qs if qs[q]["category"] == "abstain"],
    }
    for cat in ("policy", "decision", "kanban", "changed"):
        sets[cat] = [q for q in qs if qs[q]["category"] == cat]
    summary = {"seed": SEED, "n_boot": N_BOOT, "runs": RUNS, "cut_chars": CUT,
               "sets": {k: len(v) for k, v in sets.items()}, "arms": {}, "diffs": {}}
    for judge in ("haiku", "gpt"):
        lab = labels(judge)
        for sname, ids in sets.items():
            means = {}
            for arm in ARMS + POSTHOC:
                L = lab.get(arm, {})
                m = {q: statistics.mean(L[q].values()) for q in ids if q in L and len(L[q]) == RUNS}
                means[arm] = m
                if not m:
                    continue
                per_run = [100 * statistics.mean(L[q][r] for q in m) for r in range(1, RUNS + 1)]
                summary["arms"].setdefault(judge, {}).setdefault(sname, {})[arm] = {
                    "n": len(m), "acc": round(100 * statistics.mean(m.values()), 1), "ci95": boot(list(m.values())),
                    "per_run": [round(x, 1) for x in per_run], "run_sd": round(statistics.stdev(per_run), 2)}
            for arm in ("B", "C", "D") + POSTHOC:
                common = sorted(set(means[arm]) & set(means["A"]))
                if not common:
                    continue
                d = [means[arm][q] - means["A"][q] for q in common]
                if arm == "D4" and means.get("D"):  # post-hoc: 0.36.0 tool minus round 4 tool
                    cd = sorted(set(means["D"]) & set(means["D4"]))
                    dd = [means["D"][q] - means["D4"][q] for q in cd]
                    summary.setdefault("posthoc_D_minus_D4", {}).setdefault(judge, {})[sname] = {
                        "n": len(cd), "diff": round(100 * statistics.mean(dd), 1), "ci95": boot(dd),
                        "better": sum(x > 0 for x in dd), "worse": sum(x < 0 for x in dd)}
                summary["diffs"].setdefault(judge, {}).setdefault(sname, {})[arm] = {
                    "n": len(common), "diff": round(100 * statistics.mean(d), 1), "ci95": boot(d),
                    "better": sum(x > 0 for x in d), "worse": sum(x < 0 for x in d)}
    h = summary["arms"].get("haiku", {}).get("answerable", {})
    g = summary["arms"].get("gpt", {}).get("answerable", {})
    order = sorted(("B", "C", "D"), key=lambda a: (-h.get(a, {}).get("acc", -1), -g.get(a, {}).get("acc", -1),
                                                    "BCD".index(a)))
    summary["lme_arm"] = order[0]
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "contexts":
        contexts()
    elif cmd == "contexts_d4":
        contexts_d4()
    elif cmd == "read":
        read(int(rest[0]), *(int(x) for x in rest[1:2]), *([tuple(rest[2].split(","))] if len(rest) > 2 else []))
    elif cmd == "gpt":
        gpt(*(int(x) for x in rest))
    elif cmd == "stats":
        stats()
