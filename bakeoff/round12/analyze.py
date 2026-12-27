"""Round 12 analysis: saved contexts, store dumps, failure stages, stats (seed 6), GPT paired diffs, tables.

  python -m bakeoff.round12.analyze contexts     # data/ctx/r12/<arm>.jsonl (the exact reader contexts) + store dumps
  python -m bakeoff.round12.analyze all          # stages, stats, store size, results/r12_summary.json + r12_tables.md
Inputs: results/r12_answers.jsonl (Haiku judge), results/r12_gpt.jsonl (GPT judge), results/ctxpipe_replay_log.jsonl,
results/r12_forget.jsonl. Private dumps go to private/dumps/.
"""
import json
import os
import random
import sys
import types
from collections import Counter, defaultdict

from bakeoff import common
from bakeoff.round7 import stages, stats
from bakeoff.round7.prompts import SCORES

ARMS = ["control@none", "vault@33k", "ctxpipe@read", "ctxpipe+vault"]
CTXDIR = common.DATA / "ctx" / "r12"
DUMPS = common.ROOT / "private" / "dumps"
RES = common.RESULTS
SEED = 6
B = 10000


def save_contexts():
    from bakeoff.round12 import ctxpipe_replay as cr
    from bakeoff.round12.read import contexts
    CTXDIR.mkdir(parents=True, exist_ok=True)
    C = contexts()
    for arm in ARMS[1:]:
        with open(CTXDIR / f"{arm}.jsonl", "w") as f:
            for q in sorted(C):
                f.write(json.dumps({"qid": q, "context": C[q][arm]}, ensure_ascii=False) + "\n")
    ct = cr.durable_text()
    (DUMPS / "ctxpipe.txt").write_text(ct)
    (DUMPS / "ctxpipe+vault.txt").write_text(ct + "\n\n" + (DUMPS / "vault.txt").read_text(errors="ignore"))
    print("contexts + dumps written")


def run_stages():
    stages.STORE.update({"ctxpipe": "ctxpipe", "ctxpipe+vault": "ctxpipe+vault"})
    stages.ctx_file = lambda ctxdir, arm: (CTXDIR / f"{arm}.jsonl", None)
    sys.argv = ["stages", str(RES / "r12_answers.jsonl"), str(DUMPS), str(CTXDIR), str(RES / "r12_stages.jsonl")]
    stages.main()


def run_stats():
    class R(random.Random):
        def __init__(self, _seed=None):
            super().__init__(SEED)
    stats.random = types.SimpleNamespace(Random=R)
    sys.argv = ["stats", str(RES / "r12_answers.jsonl"), str(RES / "r12_gpt.jsonl"), str(RES / "r12_stats.json")]
    stats.main()


def gpt_paired():
    S = {s["id"]: s for s in json.load(open(os.environ["R7_SCENARIOS"]))["scenarios"]}
    g = defaultdict(dict)
    for r in map(json.loads, open(RES / "r12_gpt.jsonl")):
        if r["label"] != "ERROR":
            g[r["arm"]][r["qid"]] = SCORES[S[r["qid"]]["category"]][r["label"]]
    rng = random.Random(SEED)
    out = {}
    for base in ("control@none", "vault@33k"):
        for arm in ARMS:
            if arm == base:
                continue
            qs = sorted(set(g[arm]) & set(g[base]))
            d = [g[arm][q] - g[base][q] for q in qs]
            boots = sorted(100 * sum(d[rng.randrange(len(d))] for _ in d) / len(d) for _ in range(B))
            out[f"{arm} vs {base}"] = {"n": len(d), "diff": round(100 * sum(d) / len(d), 1),
                                       "ci95": [round(boots[int(0.025 * B)], 1), round(boots[int(0.975 * B) - 1], 1)]}
    return out


def haiku_paired_vs_vault():
    rows = [json.loads(x) for x in open(RES / "r12_answers.jsonl")]
    a = defaultdict(dict)
    for r in rows:
        a[r["arm"]][r["qid"]] = r["score"]
    rng = random.Random(SEED)
    out = {}
    for arm in ("ctxpipe@read", "ctxpipe+vault"):
        qs = sorted(set(a[arm]) & set(a["vault@33k"]))
        d = [a[arm][q] - a["vault@33k"][q] for q in qs]
        boots = sorted(100 * sum(d[rng.randrange(len(d))] for _ in d) / len(d) for _ in range(B))
        out[f"{arm} vs vault@33k"] = {"n": len(d), "diff": round(100 * sum(d) / len(d), 1),
                                      "ci95": [round(boots[int(0.025 * B)], 1), round(boots[int(0.975 * B) - 1], 1)]}
    return out


def near_novel():
    S = {s["id"]: s for s in json.load(open(os.environ["R7_SCENARIOS"]))["scenarios"]}
    out = defaultdict(lambda: {"near": Counter(), "novel": Counter()})
    for r in map(json.loads, open(RES / "r12_answers.jsonl")):
        if r["category"] == "corrective":
            out[r["arm"]][S[r["qid"]]["variant"]][r["label"]] += 1
    return {k: {v: dict(c) for v, c in d.items()} for k, d in out.items()}


def store_size():
    from bakeoff.round12 import ctxpipe_replay as cr
    files = [p for p in cr.MEM.rglob("*.md") if "events" not in p.relative_to(cr.MEM).parts]
    lessons = len(cr.LESSON_RE.findall(cr.lessons_split()[1]))
    adrs = len(list((cr.MEM / "decisions").glob("ADR-*.md")))
    gl = [ln for ln in (cr.MEM / "glossary.md").read_text().splitlines()[4:] if ln.startswith("|") and ln.strip("| ")]
    cand = cr.MEM / "events" / "candidates.jsonl"
    kinds = Counter(json.loads(ln)["kind"] for ln in open(cand)) if cand.exists() else Counter()
    log = [json.loads(ln) for ln in open(RES / "ctxpipe_replay_log.jsonl") if json.loads(ln)["tag"].startswith("main")]
    tot = Counter()
    for r in log:
        tot["surfaced"] += r.get("surfaced", 0)
        tot["review_calls"] += "review_chars" in r
        tot["bad_json"] += bool(r.get("bad_json"))
        for k in ("promoted", "dismissed", "unclosed"):
            tot[k] += r.get(k, 0)
        for k, v in (r.get("ops") or {}).items():
            tot["op_" + k] += v
    commits = int(cr.git("rev-list", "--count", "HEAD").strip() or 0)
    vault_chars = len((DUMPS / "vault.txt").read_text(errors="ignore"))
    return {"durable_files": len(files), "durable_chars": sum(len(p.read_text()) for p in files),
            "lessons": lessons, "adrs": adrs, "glossary_rows": len(gl), "candidates_minted": sum(kinds.values()),
            "candidates_by_kind": dict(kinds), "git_commits": commits, "vault_dump_chars": vault_chars, **tot,
            "ctx_chars_mean_decision_items": ctx_means()}


def ctx_means():
    rows = [json.loads(x) for x in open(RES / "r12_answers.jsonl")]
    return {arm: round(sum(r["context_chars"] for r in rows if r["arm"] == arm) / 24) for arm in ARMS}


def main():
    cmd = sys.argv[1]
    if cmd == "contexts":
        save_contexts()
        return
    run_stages()
    run_stats()
    st = [json.loads(x) for x in open(RES / "r12_stages.jsonl")]
    stage_counts = {arm: dict(Counter(r["stage"] for r in st if r["arm"] == arm and r["stage"])) for arm in ARMS}
    summary = {"stats": json.load(open(RES / "r12_stats.json")), "stages": stage_counts,
               "gpt_paired": gpt_paired(), "haiku_vs_vault": haiku_paired_vs_vault(), "near_novel": near_novel(),
               "store": store_size()}
    if (RES / "r12_forget.jsonl").exists():
        summary["forget"] = [json.loads(x) for x in open(RES / "r12_forget.jsonl")]
        for r in summary["forget"]:
            r.pop("answer", None)
    json.dump(summary, open(RES / "r12_summary.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("forget",)}, indent=1)[:6000])


if __name__ == "__main__":
    main()
