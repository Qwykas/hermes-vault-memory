"""Round 8d full run: retrieval arms, reader, judge, vault control, scoring.

  python3 -I src/full_eval.py retrieve <arm>     # search_default | search_verify3 | recall_default
  python3 -I src/full_eval.py read <arm> [workers]
  python3 -I src/full_eval.py judge <arm> [workers]
  python3 -I src/full_eval.py score

Arms (WOS Tablet 2, one store per question, results/full_stores.json):
  search_default   /search {user_id, query}                 (Tablet 2 default: 20 results, verify 0)
  search_verify3   /search {user_id, query, verify: 3}
  recall_default   /recall {user_id, query}
  vendor_settings  the vendor's published LongMemEval-S retrieval (paper 2608.23920 s3.1 + lme/README):
                   20 results per search, both lanes, re-ask ceiling 3. Expansion, structural/duplicate
                   filtering and the archival lane are engine-side and not request parameters, so the request
                   is exactly the search_verify3 request; the retrieval is shared, not bought twice.
                   The reader is held fixed (round 6 prompt, same Haiku), so this arm shares search_verify3's reads
                   and grades. VENDOR_READER_T (paper appendix A.3) is recorded as source data only, not used.
  vault_control    round 6's stored vault contexts ($R6/lme/ctx/vault.jsonl) re-read and re-judged now.
Reader: round 6 LME reader prompt (CoT), Haiku via the subscription proxy on :8896, max_tokens 1500.
Judge: LongMemEval's official get_anscheck_prompt, gpt-6.1-sol over the ChatGPT plan (round 6 gpt_judge).
"""
import os
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from read_judge import READER_T, context  # noqa: E402

R = Path(os.environ["R8D"])
R6 = Path(os.environ["R6"])
RES = R / "results" / "full"
RES.mkdir(parents=True, exist_ok=True)
DATA = json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))
D = {e["question_id"]: e for e in DATA}
_lock = threading.Lock()

ARMS = {
    "search_default": ("/api/v1/memory/search", {}),
    "search_verify3": ("/api/v1/memory/search", {"verify": 3}),
    "recall_default": ("/api/v1/memory/recall", {}),
}
VENDOR_READER_T = (
    "Answer the question using ONLY the retrieved memories below (each is\n"
    "prefixed with its [date]). This question is being asked on: {qdate}.\n"
    "Apply whichever of these fits the question:\n"
    "- For any 'how long ago' / 'how many days/weeks/months since' question,\n"
    "compute the duration relative to the asking date above (not any other\n"
    "today), using the memory dates.\n"
    "- If the memories give CONFLICTING values for the same fact (different\n"
    "values as of different dates), mention BOTH and note which is more recent.\n"
    "- If the question asks for ADVICE or a RECOMMENDATION, first identify this\n"
    "user's relevant preferences, interests, and past choices from the\n"
    "memories, then tailor your answer to them (not generic advice).\n"
    "- Otherwise, answer the factual question concisely and directly.\n"
    "If the answer is not in the memories, say you don't know. Answer in the\n"
    "SAME LANGUAGE as the question.\n\n"
    "Memories:\n{mems}\n\nQuestion: {q}\n\nAnswer:")


def jl(p):
    return [json.loads(x) for x in open(p)] if Path(p).exists() else []


def retrieve(arm, workers=2):
    import wos_client as w
    from full_ingest import B, usage
    if (R / "results/RECOVERY_REQUIRED.json").exists():
        raise RuntimeError("Vendor write outcomes unresolved; retrieval/scoring of partial ingests is prohibited")
    smap = json.load(open(R / "results/full_stores.json"))
    ing = {r["question_id"] for r in jl(R / "results/full_ingest.jsonl") if r["fails"] == 0} | set(json.load(open(R / "results/pilot_stores.json")))
    out = RES / f"ret_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out)}
    todo = [e["question_id"] for e in DATA if e["question_id"] in ing and e["question_id"] not in done]
    path, extra = ARMS[arm]
    u0 = usage(force=True)
    print(arm, "todo", len(todo), "balance", u0["balance_cents"], flush=True)
    if u0["balance_cents"] < 150:
        print("balance too low for a retrieval arm; stop", flush=True)
        return

    def run(qid):
        B.take()
        body = {"user_id": smap[qid], "query": D[qid]["question"], **extra}
        r, dt, h = w.call("POST", path, body, tag=f"{arm}:{smap[qid]}", timeout=180)
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": qid, "arm": arm, "secs": round(dt, 3), "raw": r}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))
    time.sleep(10)
    u1 = usage(force=True)
    k0, k1 = u0["key"], u1["key"]
    rec = {"arm": arm, "n": len(todo), "cost_cents": round(k1["cost_cents"] - k0["cost_cents"], 4),
           "in_tokens": k1["input_tokens"] - k0["input_tokens"], "out_tokens": k1["output_tokens"] - k0["output_tokens"],
           "requests": k1["requests"] - k0["requests"], "balance_after_cents": u1["balance_cents"], "t": time.time()}
    with open(RES / "ret_costs.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec), flush=True)


def prompts(arm):
    """(question_id, prompt, ctx_chars, n_mems) for every question the arm has context for."""
    out = []
    if arm == "vault_control":
        for c in jl(R6 / "lme/ctx/vault.jsonl"):
            e = D[c["question_id"]]
            out.append((e["question_id"], READER_T.format(c["context"], e["question_date"], e["question"]),
                        len(c["context"]), None))
        return out
    src = "search_verify3" if arm == "vendor_settings" else arm
    for r in jl(RES / f"ret_{src}.jsonl"):
        e = D[r["question_id"]]
        ctx, n = context(src, r["raw"])
        # Keep the reader identical across arms as required by the experiment.
        # The vendor prompt is recorded above as source data only, not used.
        p = READER_T.format(ctx, e["question_date"], e["question"])
        out.append((e["question_id"], p, len(ctx), n))
    return out


def read(arm, workers=6):
    import openai
    cli = openai.OpenAI(base_url="http://127.0.0.1:8896/r8d-lme-reader/v1", api_key="local-subscription-proxy",
                        timeout=900)
    out = RES / f"hyp_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out) if not r["hypothesis"].startswith("ERROR")}
    todo = [p for p in prompts(arm) if p[0] not in done]
    print(arm, "to read", len(todo), flush=True)

    def run(item):
        qid, prompt, nch, n = item
        hyp = ""
        for a in range(5):
            try:
                c = cli.chat.completions.create(model="claude-haiku-4-5",
                                                messages=[{"role": "user", "content": prompt}], max_tokens=1500)
                hyp = (c.choices[0].message.content or "").strip()
                if hyp:
                    break
            except Exception as ex:  # noqa: BLE001
                hyp = f"ERROR: {ex}"
            time.sleep(10 * (a + 1))
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": qid, "arm": arm, "ctx_chars": nch, "n_mems_used": n,
                                "hypothesis": hyp}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))


def judge(arm, workers=6):
    src = (R6 / "lme/src/LongMemEval/src/evaluation/evaluate_qa.py").read_text()
    ns = {}
    exec(src[src.index("def get_anscheck_prompt"): src.index("if __name__")], ns)
    get_prompt = ns["get_anscheck_prompt"]
    sys.path.insert(0, str(R6 / "scripts"))
    import gpt_judge
    hyps = {}
    for h in jl(RES / f"hyp_{arm}.jsonl"):
        if not h["hypothesis"].startswith("ERROR") and h["hypothesis"]:
            hyps[h["question_id"]] = h
    out = RES / f"eval_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out) if not r["judge_raw"].startswith("ERROR")}
    todo = [h for q, h in hyps.items() if q not in done]
    print(arm, "to judge", len(todo), flush=True)

    def run(h):
        e = D[h["question_id"]]
        p = get_prompt(e["question_type"], e["question"], e["answer"], h["hypothesis"],
                       abstention="_abs" in e["question_id"])
        txt = "ERROR"
        for a in range(6):
            try:
                txt, _, _ = gpt_judge.call_plain("gpt-6.1-sol", p)
                break
            except Exception as ex:  # noqa: BLE001
                txt = f"ERROR {ex}"
                time.sleep(5 * 2 ** a)
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": h["question_id"], "arm": arm, "question_type": e["question_type"],
                                "judge_raw": txt[:200], "label": "yes" in txt.lower()}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))


if __name__ == "__main__":
    cmd, arm, *rest = sys.argv[1:] + [""] * (2 - len(sys.argv[1:]))
    if cmd == "retrieve":
        retrieve(arm, *(int(x) for x in rest))
    elif cmd == "read":
        read(arm, *(int(x) for x in rest))
    elif cmd == "judge":
        judge(arm, *(int(x) for x in rest))
