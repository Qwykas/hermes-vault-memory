"""Round 10: contexts, reader and the two judges for the public LongMemEval-S sets.

  python -I read_judge.py contexts [ABCD]          # results/ctx/<arm>.jsonl for A, B, C, D (no LLM)
  python -I read_judge.py read <arm> <run> [w]     # Haiku reader, round 6 / 8d prompt, max_tokens 1500
  python -I read_judge.py judge_haiku <arm> <run> [w]
  python -I read_judge.py judge_gpt <arm> <run> [w]   # run with HERMES_HOME unset (ChatGPT-plan login)

Reader: round 6 lme_run.py READER_T, Haiku via the subscription proxy. Judge 1: LongMemEval's official
get_anscheck_prompt sent to Haiku through the same proxy. Judge 2: the same prompt on gpt-6.1-sol over the ChatGPT
plan (round 6 scripts/gpt_judge.call_plain), as in round 8d. Arm D exists for knowledge-update questions only.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common10 as c  # noqa: E402

READER_T = ("I will give you several history chats between you and a user. Please answer the question based on the "
            "relevant chat history. Answer the question step by step: first extract all the relevant information, and "
            "then reason over the information to get the answer.\n\n\nHistory Chats:\n\n{}\n\nCurrent Date: {}\n"
            "Question: {}\nAnswer (step by step):")
ARMS = ("A", "B", "C", "D")
R6 = Path(os.environ.get("R6", "."))


def arm_ids(arm):
    return c.ku_ids() if arm == "D" else c.all_ids()


def contexts(arms=ARMS):
    rk = {r["question_id"]: r["ranked"] for r in c.jsonl(c.RES / "ranked.jsonl")}
    for arm in arms:
        tables = None
        if arm != "A":
            p = c.RES / "overlay" / f"{arm}.jsonl"
            if not p.exists():
                print("no overlay yet for", arm)
                continue
            tables = {r["question_id"]: c.Overlay.load(r["rows"]) for r in c.jsonl(p)}
        out = c.RES / "ctx" / f"{arm}.jsonl"
        out.unlink(missing_ok=True)
        for q in arm_ids(arm):
            ctx, picked, fired = c.assemble(c.data()[q], rk[q], tables[q] if tables else None)
            c.append(out, {"question_id": q, "context": ctx, "picked": picked, "fired": fired,
                           "rows": len(tables[q].rows) if tables else 0})
        print(arm, "contexts", len(arm_ids(arm)))


def read(arm, run, workers=6):
    ctx = {r["question_id"]: r["context"] for r in c.jsonl(c.RES / "ctx" / f"{arm}.jsonl")}
    out = c.RES / "reads" / f"{arm}_r{run}.jsonl"
    done = {r["question_id"] for r in c.jsonl(out) if not r["hypothesis"].startswith("ERROR")}
    todo = [q for q in arm_ids(arm) if q not in done]
    print(arm, run, "to read", len(todo), flush=True)

    def go(q):
        c.check_stop()
        e = c.data()[q]
        prompt = READER_T.format(ctx[q], e["question_date"], e["question"])
        hyp = ""
        for a in range(4):
            try:
                r = c.client(f"r10-read-{arm}").chat.completions.create(
                    model="claude-haiku-4-5", messages=[{"role": "user", "content": prompt}], max_tokens=1500)
                hyp = (r.choices[0].message.content or "").strip()
                break
            except Exception as ex:  # noqa: BLE001
                hyp = f"ERROR: {ex}"
                time.sleep(10 * (a + 1))
        c.append(out, {"question_id": q, "arm": arm, "run": run, "ctx_chars": len(ctx[q]), "hypothesis": hyp})

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, todo))


def get_prompt_fn():
    src = (R6 / "lme/src/LongMemEval/src/evaluation/evaluate_qa.py").read_text()
    ns = {}
    exec(src[src.index("def get_anscheck_prompt"): src.index("if __name__")], ns)  # official prompt builder only
    return ns["get_anscheck_prompt"]


def judge(arm, run, which, workers=6):
    get_prompt = get_prompt_fn()
    hyps = {r["question_id"]: r["hypothesis"] for r in c.jsonl(c.RES / "reads" / f"{arm}_r{run}.jsonl")
            if not r["hypothesis"].startswith("ERROR")}
    out = c.RES / f"judge_{which}" / f"{arm}_r{run}.jsonl"
    done = {r["question_id"] for r in c.jsonl(out) if not r["judge_raw"].startswith("ERROR")}
    todo = [q for q in arm_ids(arm) if q in hyps and q not in done]
    print(arm, run, which, "to judge", len(todo), flush=True)
    if which == "gpt":
        assert "HERMES_HOME" not in os.environ, "run the GPT judge with HERMES_HOME unset"
        sys.path.insert(0, str(R6 / "scripts"))
        import gpt_judge

    def go(q):
        c.check_stop()
        e = c.data()[q]
        p = get_prompt(e["question_type"], e["question"], e["answer"], hyps[q], abstention="_abs" in q)
        txt = "ERROR"
        for a in range(5):
            try:
                if which == "gpt":
                    txt, _, _ = gpt_judge.call_plain("gpt-6.1-sol", p)
                else:
                    r = c.client("r10-judge-haiku").chat.completions.create(
                        model="claude-haiku-4-5", messages=[{"role": "user", "content": p}], max_tokens=50)
                    txt = (r.choices[0].message.content or "").strip()
                break
            except Exception as ex:  # noqa: BLE001
                txt = f"ERROR {ex}"
                time.sleep(5 * 2 ** a)
        c.append(out, {"question_id": q, "arm": arm, "run": run, "question_type": e["question_type"],
                       "judge_raw": txt[:200], "label": "yes" in txt.lower()})

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, todo))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "contexts":
        contexts(tuple(sys.argv[2]) if len(sys.argv) > 2 else ARMS)
    elif cmd == "read":
        read(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 6)
    elif cmd in ("judge_haiku", "judge_gpt"):
        judge(sys.argv[2], int(sys.argv[3]), cmd.split("_")[1], int(sys.argv[4]) if len(sys.argv) > 4 else 6)
