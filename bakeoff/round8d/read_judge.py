"""Round 8d: reader + judge on the WOS pilot retrievals, the round 6 LME setup unchanged.

Reader: round 6 lme_run.py READER_T (official LME CoT reader prompt), Haiku via the subscription proxy
(r8d copy of sdk_proxy.py on 127.0.0.1:8896), max_tokens 1500.
Judge: round 6's LME judge, i.e. LongMemEval's official get_anscheck_prompt with gpt-6.1-sol over the
ChatGPT plan (round 6 scripts/gpt_judge.call_plain). Run with HERMES_HOME unset.
Context: the arm's memories in the engine's own order (vendor: "already ordered best-first, do not re-sort"),
one line each "[date] speaker: text", cut at 33,000 chars (round 6's equal budget).

  python read_judge.py read|judge|score
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(os.environ["R8D"])
R6 = Path(os.environ["R6"])
D = {e["question_id"]: e for e in json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))}
BUDGET = 33000
READER_T = ("I will give you several history chats between you and a user. Please answer the question based on the "
            "relevant chat history. Answer the question step by step: first extract all the relevant information, and "
            "then reason over the information to get the answer.\n\n\nHistory Chats:\n\n{}\n\nCurrent Date: {}\n"
            "Question: {}\nAnswer (step by step):")
RES = R / "results"
_lock = threading.Lock()


def line(m):
    if isinstance(m, str):
        return m.strip()
    who = "assistant" if m.get("speaker") == "me" else "user"
    t = m.get("time") or m.get("event_date") or (m.get("metadata") or {}).get("event_date") or ""
    return f"[{t}] {who}: {(m.get('content') or '').strip()}"


def blocks(arm, raw):
    """Everything the endpoint hands back, in its own order.
    /search: the user lane `memories`, then the assistant lane `self_memories` (the vendor harness's lanes=both).
    /recall: long_term.memories, short_term.turns, then context.around_top_memory (the docs' one-call LLM context)."""
    if arm.startswith("search"):
        return list(raw.get("memories") or []) + list(raw.get("self_memories") or [])
    lt = raw.get("long_term") or {}
    st = raw.get("short_term") or {}
    cx = raw.get("context") or {}
    lt = lt.get("memories", []) if isinstance(lt, dict) else lt
    st = st.get("turns", []) if isinstance(st, dict) else st
    cx = cx.get("around_top_memory", []) if isinstance(cx, dict) else [cx]
    return list(lt) + list(st) + list(cx)


def context(arm, raw):
    out, used, n = [], 0, 0
    for m in blocks(arm, raw):
        s = line(m)
        if used >= BUDGET:
            break
        out.append(s[: BUDGET - used])
        used += len(s) + 2
        n += 1
    return "\n\n".join(out), n


def read(workers=4):
    sys.path.insert(0, str(R6 / "repo"))
    import openai
    cli = openai.OpenAI(base_url="http://127.0.0.1:8896/r8d-lme-reader/v1", api_key="local-subscription-proxy",
                        timeout=600)
    rows = [json.loads(l) for l in open(RES / "pilot_retrieval.jsonl")]
    out = RES / "pilot_hyp.jsonl"
    done = {(json.loads(l)["question_id"], json.loads(l)["arm"]) for l in open(out)} if out.exists() else set()
    todo = [r for r in rows if (r["question_id"], r["arm"]) not in done]

    def run(r):
        e = D[r["question_id"]]
        ctx, n = context(r["arm"], r["raw"])
        prompt = READER_T.format(ctx, e["question_date"], e["question"])
        hyp = ""
        for a in range(4):
            try:
                c = cli.chat.completions.create(model="claude-haiku-4-5", messages=[{"role": "user", "content": prompt}],
                                                max_tokens=1500)
                hyp = (c.choices[0].message.content or "").strip()
                break
            except Exception as ex:  # noqa: BLE001
                hyp = f"ERROR: {ex}"
                time.sleep(10 * (a + 1))
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": r["question_id"], "arm": r["arm"], "ctx_chars": len(ctx),
                                "n_mems_used": n, "hypothesis": hyp}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))


def judge(workers=4):
    src = (R6 / "lme/src/LongMemEval/src/evaluation/evaluate_qa.py").read_text()
    ns = {}
    exec(src[src.index("def get_anscheck_prompt"): src.index("if __name__")], ns)
    get_prompt = ns["get_anscheck_prompt"]
    sys.path.insert(0, str(R6 / "scripts"))
    import gpt_judge
    hyps = [json.loads(l) for l in open(RES / "pilot_hyp.jsonl")]
    out = RES / "pilot_eval.jsonl"
    done = {(json.loads(l)["question_id"], json.loads(l)["arm"]) for l in open(out)
            if "ERROR" not in json.loads(l)["judge_raw"][:5]} if out.exists() else set()
    todo = [h for h in hyps if (h["question_id"], h["arm"]) not in done]

    def run(h):
        e = D[h["question_id"]]
        p = get_prompt(e["question_type"], e["question"], e["answer"], h["hypothesis"],
                       abstention="_abs" in e["question_id"])
        txt = "ERROR"
        for a in range(5):
            try:
                txt, _, _ = gpt_judge.call_plain("gpt-6.1-sol", p)
                break
            except Exception as ex:  # noqa: BLE001
                txt = f"ERROR {ex}"
                time.sleep(5 * 2 ** a)
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": h["question_id"], "arm": h["arm"], "question_type": e["question_type"],
                                "judge_raw": txt[:200], "label": "yes" in txt.lower()}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))


if __name__ == "__main__":
    {"read": read, "judge": judge}[sys.argv[1]]()
