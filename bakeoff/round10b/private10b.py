"""Round 10b, arm E on round 10's private secondary set (U1-U8, C01-C07). Aggregates only are published.

Uses round 10's private.py unchanged (same env vars, same frozen captures, same readers and judges). Arm E output
goes to $R10/private/results/r10b/ so round 10's files are never touched.

  python private10b.py ctx                # r10b/ctx.jsonl: arm E contexts (+ same_as_A, label, dropped)
  python private10b.py prefill <run>      # reuse A's answer + both judge labels where E's context == A's
  python private10b.py read <run> [w]     # round 10 private.read on the changed contexts only
  python private10b.py judge_gpt <run>    # round 10 private.judge_gpt (HERMES_HOME unset)
  python private10b.py stats --seed 6 --runs 1,2,3,4,5
"""
import argparse
import json
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round10"))
sys.path.insert(0, str(HERE))
import common10 as c  # noqa: E402
import private as p10  # noqa: E402
import route  # noqa: E402

BASE = p10.OUT
OUT = BASE / "r10b"


def render(hits):
    return "\n\n".join(f"### [{i}] {h['title']}\nnote: {h['path']} | date: {h['date']} | bm25: {h['score']}\n\n"
                       f"{h['excerpt']}" for i, h in enumerate(hits, 1))


def ctx():
    meta = {p: d for p, d, _t, _b in p10.notes()}
    out = OUT / "ctx.jsonl"
    out.unlink(missing_ok=True)
    for kind, it in p10.items():
        q = p10.query(kind, it)
        ref, hits = p10.stored_hits(kind, it)
        a_ctx = ref[:p10.BUDGET]
        lab, cues = route.classify(q)
        dropped, fb, ctx_e = 0, False, a_ctx
        if lab == "STATE":
            kept, dropped = route.latest_per_topic(
                hits, q, lambda h: h["excerpt"],
                lambda h: meta.get(h["path"], h["date"].replace("-", "/") + " (n) 00:00"),
                lambda h: h["path"])
            if not kept:
                fb = True
            elif dropped:
                ctx_e = render(kept)[:p10.BUDGET]
        c.append(out, {"id": it["id"], "kind": kind, "arm": "E", "context": ctx_e, "label": lab, "cues": cues,
                       "dropped_hits": dropped, "fallback": fb, "same_as_A": ctx_e == a_ctx,
                       "render_matches_ref": render(hits) == ref})
    rows = c.jsonl(out)
    print("private E contexts", len(rows), "STATE", sum(r["label"] == "STATE" for r in rows),
          "same as A", sum(r["same_as_A"] for r in rows),
          "render==ref", sum(r["render_matches_ref"] for r in rows))


def prefill(run):
    same = {r["id"] for r in c.jsonl(OUT / "ctx.jsonl") if r["same_as_A"]}
    for name in (f"answers_r{run}.jsonl", f"gpt_r{run}.jsonl"):
        dst = OUT / name
        have = {r["id"] for r in c.jsonl(dst)}
        n = 0
        for r in c.jsonl(BASE / name):
            if r["arm"] == "A" and r["id"] in same and r["id"] not in have and r["label"] != "ERROR":
                c.append(dst, dict(r, arm="E", reused_from="A"))
                have.add(r["id"])
                n += 1
        print(name, "prefilled", n)


def _use_r10b_dir():
    p10.OUT = OUT  # read()/judge_gpt() resolve ctx.jsonl, answers_r*.jsonl and gpt_r*.jsonl under OUT


def stats(seed, runs):
    res = {"seed": seed, "runs": runs}
    for judge, pat in (("haiku", "answers_r{}.jsonl"), ("gpt", "gpt_r{}.jsonl")):
        sc = {}
        for run in runs:
            for base, arm in ((BASE, "A"), (OUT, "E")):
                for r in c.jsonl(base / pat.format(run)):
                    if r["arm"] == arm and r["score"] is not None and r["label"] != "ERROR":
                        sc.setdefault((arm, r["id"]), {})[run] = r["score"]
        m = {k: statistics.mean(v.values()) for k, v in sc.items() if len(v) == len(runs)}
        for subset, ids in (("all15", p10.U_IDS + p10.C_IDS), ("U", p10.U_IDS), ("C", p10.C_IDS)):
            for arm in ("A", "E"):
                v = [m[(arm, i)] for i in ids if (arm, i) in m]
                if v:
                    res.setdefault(judge, {}).setdefault(subset, {})[arm] = {
                        "n": len(v), "score": round(100 * statistics.mean(v), 1)}
            d = [m[("E", i)] - m[("A", i)] for i in ids if ("E", i) in m and ("A", i) in m]
            if d:
                rng = random.Random(seed)
                bs = sorted(statistics.mean(d[rng.randrange(len(d))] for _ in d) for _ in range(10000))
                res[judge][subset]["E-A"] = {"n": len(d), "diff": round(100 * statistics.mean(d), 1),
                                             "ci95": [round(100 * bs[250], 1), round(100 * bs[9749], 1)]}
    rows = c.jsonl(OUT / "ctx.jsonl")
    res["routing"] = {"STATE": sum(r["label"] == "STATE" for r in rows), "n": len(rows),
                      "changed_contexts": sum(not r["same_as_A"] for r in rows),
                      "fallback": sum(r["fallback"] for r in rows)}
    (OUT / "summary_private_E.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    if cmd == "ctx":
        ctx()
    elif cmd == "prefill":
        prefill(int(sys.argv[2]))
    elif cmd == "read":
        _use_r10b_dir()
        p10.read(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 4)
    elif cmd == "judge_gpt":
        _use_r10b_dir()
        p10.judge_gpt(int(sys.argv[2]))
    elif cmd == "stats":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--seed", type=int, required=True)
        ap.add_argument("--runs", default="1,2,3,4,5")
        a = ap.parse_args()
        stats(a.seed, [int(x) for x in a.runs.split(",")])
