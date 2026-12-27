"""Round 12 reader + Haiku judge (categories 1-3), round 7's frozen prompts and functions, four fixed arms.

  python -m bakeoff.round12.read [workers]
Arms (results/r12_answers.jsonl, private: replies can quote the history; resume-safe):
  control@none       no memory
  vault@33k          round 7's captured vault contexts (data/ctx/vault@pad.jsonl), first 33,000 chars (as round 7)
  ctxpipe@read       ctxpipe read-order context (data/ctx/ctxpipe@read.jsonl), capped at 60,000 chars
  ctxpipe+vault      the ctxpipe block (same cap) followed by the vault@33k block
"""
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from bakeoff import common
from bakeoff.round7.prompts import SCORES
from bakeoff.round7.read import judge, load, read, scenarios

OUT = common.RESULTS / "r12_answers.jsonl"
CTX_CAP, VAULT_CAP = 60000, 33000
CATS = ("corrective", "superseded", "contradiction")
_lock = threading.Lock()


def contexts():
    vault = load(common.DATA / "ctx" / "vault@pad.jsonl")
    cp = load(common.DATA / "ctx" / "ctxpipe@read.jsonl")
    out = {}
    for q in vault:
        v = vault[q]["context"][:VAULT_CAP]
        c = cp[q]["context"][:CTX_CAP]
        out[q] = {"control@none": "", "vault@33k": v, "ctxpipe@read": c,
                  "ctxpipe+vault": c + "\n\n=== vault_search results\n" + v}
    return out


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    S = scenarios()
    C = contexts()
    jobs = [(arm, S[q], ctx) for q in sorted(C) if S[q]["category"] in CATS for arm, ctx in C[q].items()]
    done = set()
    if OUT.exists():
        done = {(r["arm"], r["qid"]) for r in map(json.loads, open(OUT)) if r["label"] != "ERROR"}
    jobs = [j for j in jobs if (j[0], j[1]["id"]) not in done]
    print(f"{len(jobs)} jobs", flush=True)

    def run(j):
        arm, s, ctx = j
        ans = read(f"r12-{arm.split('@')[0]}", s["situation"], ctx)
        g = judge(s, ans, tag="r12-judge")
        rec = {"system": arm.split("@")[0], "arm": arm, "qid": s["id"], "category": s["category"],
               "context_chars": len(ctx), "answer": ans, "label": g.get("label"),
               "states_rule": g.get("states_rule"), "why": g.get("why", ""),
               "score": SCORES[s["category"]].get(g.get("label"))}
        with _lock, open(OUT, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"{arm} {s['id']} {rec['label']}", flush=True)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, jobs))


if __name__ == "__main__":
    main()
