"""Round 8e: WOS rerun on the vendor-restored r8d stores. Reader, judge, prompt and budget are round 8d's, unchanged.

  python3 -I src/r8e_eval.py retrieve <arm> [limit]   # limit=10 is the cost pilot; rerun without it to finish
  python3 -I src/r8e_eval.py read <arm> [workers]
  python3 -I src/r8e_eval.py judge <arm> [workers]

Arms (pre-registered before any reads, 2026-12-14):
  search_verify3_expand  F   tablet-2  /search {user_id, query, verify: 3, expand: true}  (vendor's LME setting)
  search_scroll2         G   scroll-2  /search {user_id, query}                           (Scroll 2 at defaults)
  recall_scroll2         G2  scroll-2  /recall {user_id, query}                           (docs: "for an LLM's context use /recall")
Stop line: no retrieval call is made while the balance is below 2,000 cents + this arm's remaining estimate.
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "round8d"))  # round 8d modules, unchanged
import full_eval as fe  # noqa: E402  (r8d reader/judge, unchanged)
from read_judge import READER_T, context  # noqa: E402

R = Path(os.environ["R8D"])
RES = R / "results" / "r8e"
RES.mkdir(parents=True, exist_ok=True)
DATA, D = fe.DATA, fe.D
STOP_LINE_CENTS = 2000
_lock = threading.Lock()
ARMS = {
    "search_verify3_expand": ("tablet-2", "/api/v1/memory/search", {"verify": 3, "expand": True}),
    "search_scroll2": ("scroll-2", "/api/v1/memory/search", {}),
    "recall_scroll2": ("scroll-2", "/api/v1/memory/recall", {}),
}
jl = fe.jl


def retrieve(arm, limit=0, workers=2):
    import wos_client as w
    from full_ingest import B, usage
    if (RES / "STOP").exists():
        raise SystemExit("STOP present")
    smap = json.load(open(R / "results/full_stores.json"))
    model, path, extra = ARMS[arm]
    out = RES / f"ret_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out)}
    todo = [e["question_id"] for e in DATA if e["question_id"] not in done]
    if limit:
        todo = todo[:limit]
    u0 = usage(force=True)
    prior = [c for c in jl(RES / "ret_costs.jsonl") if c["arm"] == arm and c["n"]]
    per_q = (sum(c["cost_cents"] for c in prior) / sum(c["n"] for c in prior)) if prior else 2.0
    need = STOP_LINE_CENTS + per_q * len(todo) * 1.5
    print(arm, "todo", len(todo), "balance", u0["balance_cents"], "need", round(need, 1), flush=True)
    if u0["balance_cents"] < need:
        (RES / "STOP").write_text(f"balance {u0['balance_cents']} < need {need} for {arm}\n")
        raise SystemExit("stop line")
    errs = []

    def run(qid):
        if (RES / "STOP").exists():
            return
        B.take()
        body = {"user_id": smap[qid], "query": D[qid]["question"], **extra}
        try:
            r, dt, h = w.call("POST", path, body, model=model, tag=f"r8e:{arm}:{smap[qid]}", timeout=180)
        except Exception as ex:  # noqa: BLE001
            errs.append((qid, repr(ex)[:300]))
            return
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": qid, "arm": arm, "model": model, "secs": round(dt, 3),
                                "model_header": h.get("X-Wos-Model"), "raw": r}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))
    time.sleep(10)
    u1 = usage(force=True)
    k0, k1 = u0["key"], u1["key"]
    rec = {"arm": arm, "n": len(todo) - len(errs), "errors": errs, "cost_cents": round(k1["cost_cents"] - k0["cost_cents"], 4),
           "in_tokens": k1["input_tokens"] - k0["input_tokens"], "out_tokens": k1["output_tokens"] - k0["output_tokens"],
           "requests": k1["requests"] - k0["requests"], "balance_before_cents": u0["balance_cents"],
           "balance_after_cents": u1["balance_cents"], "pilot": bool(limit), "t": time.time()}
    with open(RES / "ret_costs.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec), flush=True)


def prompts(arm):
    out = []
    for r in jl(RES / f"ret_{arm}.jsonl"):
        e = D[r["question_id"]]
        ctx, n = context(arm, r["raw"])
        out.append((e["question_id"], READER_T.format(ctx, e["question_date"], e["question"]), len(ctx), n))
    return out


if __name__ == "__main__":
    cmd, arm, *rest = sys.argv[1:]
    rest = [int(x) for x in rest]
    if cmd == "retrieve":
        retrieve(arm, *rest)
    else:
        # Reuse round 8d's read/judge verbatim, pointed at this round's files.
        fe.RES = RES
        fe.prompts = prompts
        {"read": fe.read, "judge": fe.judge}[cmd](arm, *rest)
