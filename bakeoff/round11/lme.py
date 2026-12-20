"""Round 11, step 2: public LongMemEval-S (500 questions) through the YantrikDB plugin's Hermes hooks.

  python -I lme.py one <store> <qid>          one question, fresh HERMES_HOME + store (run inside the sandbox):
                                              store user|conversation -> ctx_<store>.jsonl {block, tool}
  python -I lme.py cap <store> [workers]      driver: runs `one` per question in sandboxed subprocesses (resumable)
  python -I lme.py read <arm> [workers]       Haiku reader (round 6/8d official CoT READER_T, 33,000-char context)
  python -I lme.py judge <arm> haiku|gpt [w]  LongMemEval's official get_anscheck_prompt, Haiku or gpt-6.1-sol
  python -I lme.py evidence                   LLM-free evidence presence in the exact reader context (all arms)
  python -I lme.py stats                      accuracy + paired bootstrap vs vault control (seed 6, 10,000)

Arms: B = auto-recall block (store user), C = auto-recall block (store conversation), D = recall tool result alone
(store user), vault = round 6's stored vault contexts re-read now (same-run control).
Replay (frozen in DESIGN.md): each haystack session, in haystack order, is one Hermes session (id s000..s0NN) through
the real MemoryManager: initialize_all, then per exchange (a user message plus the assistant messages after it)
on_turn_start(n, user) + sync_all(user, assistant) + flush + drain, then on_session_end + shutdown_all. Every message
text is prefixed with its session date "[2023/05/30 (Tue) 11:27] " (the private corpus carries the same kind of
prefix; the plugin stamps wall-clock time). The question is asked as turn 1 of a new session: on_turn_start(1, q),
prefetch_all(q) -> block; handle_tool_call("yantrikdb_recall", {"query": q}) -> tool.
"""
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R11 = Path(os.environ["R11"])
R6 = Path(os.environ["R6"])
RES = R11 / "results" / "lme"
DATA = R6 / "lme/data/longmemeval_s_cleaned.json"
BUDGET = 33000
SEED = 6
N_BOOT = 10000
TOOL = "[yantrikdb_recall tool result]\n"
# identical to round 6 lme_run.py / round 8d read_judge.py READER_T
READER_T = ("I will give you several history chats between you and a user. Please answer the question based on the "
            "relevant chat history. Answer the question step by step: first extract all the relevant information, and "
            "then reason over the information to get the answer.\n\n\nHistory Chats:\n\n{}\n\nCurrent Date: {}\n"
            "Question: {}\nAnswer (step by step):")
ARM_SRC = {"B": ("user", "block"), "C": ("conversation", "block"), "D": ("user", "tool")}
_lock = threading.Lock()
_D = None


def data():
    global _D
    if _D is None:
        _D = {e["question_id"]: e for e in json.load(open(DATA))}
    return _D


def jl(p):
    try:
        return [json.loads(x) for x in open(p)]
    except FileNotFoundError:
        return []


def exchanges(session, date):
    """[(user, assistant)] — a user message plus the assistant messages after it; leading assistant messages form an
    exchange with an empty user message."""
    out = []
    for m in session:
        txt = f"[{date}] {m['content']}"
        if m["role"] == "user" or not out:
            out.append([txt if m["role"] == "user" else "", "" if m["role"] == "user" else txt])
        else:
            out[-1][1] = (out[-1][1] + "\n\n" + txt) if out[-1][1] else txt
    return [tuple(x) for x in out]


# ---------------------------------------------------------------- one question (sandboxed subprocess)
def one(store, qid):
    e = data()[qid]
    home = R11 / "lme/homes" / f"{store}-{qid}"
    if home.exists():
        shutil.rmtree(home)
    (home / "plugins").mkdir(parents=True)
    shutil.copytree(R11 / "homes/B/plugins/yantrikdb", home / "plugins/yantrikdb")
    (home / "config.yaml").write_text("memory:\n  provider: yantrikdb\n  memory_enabled: false\n"
                                      "  user_profile_enabled: false\n")
    os.environ.pop("YANTRIKDB_CAPTURE", None)
    if store == "conversation":
        (home / ".env").write_text("YANTRIKDB_CAPTURE=conversation\n")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from bakeoff import replay as rp
    rp._isolate(str(home))
    from agent.memory_manager import MemoryManager
    from plugins.memory import load_memory_provider

    def manager(sid):
        p = load_memory_provider("yantrikdb")
        m = MemoryManager()
        m.add_provider(p)
        m.initialize_all(session_id=sid, platform="cli", hermes_home=str(home), agent_context="primary")
        return m, p

    t0 = time.time()
    errs, n_ex = [], 0
    for i, (sess, date) in enumerate(zip(e["haystack_sessions"], e["haystack_dates"], strict=True)):
        sid = f"s{i:03d}"
        m, p = manager(sid)
        msgs = []
        for n, (u, a) in enumerate(exchanges(sess, date), 1):
            m.on_turn_start(n, u)
            pair = [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
            msgs += pair
            m.sync_all(u, a, session_id=sid, messages=pair)
            if not m.flush_pending(timeout=300):
                errs.append(f"{sid} turn {n}: write still running")
            rp._drain_provider_threads(p, 300)
            n_ex += 1
        m.on_session_end(msgs)
        m.flush_pending(timeout=300)
        rp._drain_provider_threads(p, 300)
        m.shutdown_all()
    ingest_s = time.time() - t0
    m, p = manager("ask")
    t1 = time.time()
    m.on_turn_start(1, e["question"])
    block = m.prefetch_all(e["question"], session_id="ask") or ""
    block_s = time.time() - t1
    t2 = time.time()
    tool = m.handle_tool_call("yantrikdb_recall", {"query": e["question"]})
    tool_s = time.time() - t2
    m.shutdown_all()
    rec = {"question_id": qid, "store": store, "block": block, "tool": tool, "ingest_s": round(ingest_s, 1),
           "block_ms": round(1000 * block_s, 1), "tool_ms": round(1000 * tool_s, 1), "exchanges": n_ex,
           "errors": errs[:5], "n_errors": len(errs)}
    with open(RES / f"ctx_{store}.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    shutil.rmtree(home)
    print(qid, store, f"ingest={ingest_s:.1f}s block={len(block)} tool={len(tool)}", flush=True)


def cap(store, workers=6):
    RES.mkdir(parents=True, exist_ok=True)
    done = {r["question_id"] for r in jl(RES / f"ctx_{store}.jsonl")}
    todo = [q for q in data() if q not in done]
    print(store, "to capture", len(todo), flush=True)
    sb = str(R11 / "sbx/run.sh")
    py = os.environ["PY"]

    def go(qid):
        for attempt in range(2):
            r = subprocess.run([sb, py, "-I", __file__, "one", store, qid], capture_output=True, text=True,
                               timeout=1800)
            if r.returncode == 0:
                return
            with _lock, open(RES / f"cap_errors_{store}.log", "a") as f:
                f.write(f"{qid} attempt {attempt} rc={r.returncode}\n{r.stderr[-2000:]}\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, todo))


# ---------------------------------------------------------------- contexts per arm
def contexts(arm):
    """{qid: context string handed to the reader (already cut to BUDGET)}"""
    if arm == "vault":
        return {r["question_id"]: r["context"][:BUDGET] for r in jl(R6 / "lme/ctx/vault.jsonl")}
    store, part = ARM_SRC[arm]
    out = {}
    for r in jl(RES / f"ctx_{store}.jsonl"):
        c = r["block"] if part == "block" else TOOL + r["tool"]
        out[r["question_id"]] = c[:BUDGET]
    return out


def read(arm, workers=6):
    import openai
    cli = openai.OpenAI(base_url=os.environ["BAKEOFF_LLM_BASE_URL"].replace("{tag}", f"r11-lme-{arm}-reader"),
                        api_key="local-subscription-proxy", timeout=900)
    out = RES / f"hyp_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out) if not r["hypothesis"].startswith("ERROR")}
    ctx = contexts(arm)
    todo = [q for q in data() if q in ctx and q not in done]
    print(arm, "to read", len(todo), flush=True)

    def go(qid):
        e = data()[qid]
        prompt = READER_T.format(ctx[qid] or "(no memory available)", e["question_date"], e["question"])
        hyp = ""
        for a in range(5):
            try:
                c = cli.chat.completions.create(model="claude-haiku-4-5", max_tokens=1500,
                                                messages=[{"role": "user", "content": prompt}])
                hyp = (c.choices[0].message.content or "").strip()
                if hyp:
                    break
            except Exception as ex:  # noqa: BLE001
                hyp = f"ERROR: {ex}"
            time.sleep(10 * (a + 1))
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": qid, "arm": arm, "ctx_chars": len(ctx[qid]), "hypothesis": hyp}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, todo))


def judge(arm, which, workers=6):
    src = (R6 / "lme/src/LongMemEval/src/evaluation/evaluate_qa.py").read_text()
    ns = {}
    exec(src[src.index("def get_anscheck_prompt"): src.index("if __name__")], ns)  # official prompt builder only
    get_prompt = ns["get_anscheck_prompt"]
    if which == "gpt":
        import importlib.util
        spec = importlib.util.spec_from_file_location("g6", str(R6 / "scripts/gpt_judge.py"))
        g6 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g6)
        call = lambda p: g6.call_plain("gpt-6.1-sol", p)[0]  # noqa: E731
    else:
        import openai
        cli = openai.OpenAI(base_url=os.environ["BAKEOFF_LLM_BASE_URL"].replace("{tag}", "r11-lme-judge-haiku"),
                            api_key="local-subscription-proxy", timeout=600)
        call = lambda p: cli.chat.completions.create(  # noqa: E731
            model="claude-haiku-4-5", max_tokens=50, messages=[{"role": "user", "content": p}]
        ).choices[0].message.content or ""
    hyps = {h["question_id"]: h for h in jl(RES / f"hyp_{arm}.jsonl")
            if h["hypothesis"] and not h["hypothesis"].startswith("ERROR")}
    out = RES / f"judge_{which}_{arm}.jsonl"
    done = {r["question_id"] for r in jl(out) if not r["judge_raw"].startswith("ERROR")}
    todo = [h for q, h in hyps.items() if q not in done]
    print(arm, which, "to judge", len(todo), flush=True)

    def go(h):
        e = data()[h["question_id"]]
        p = get_prompt(e["question_type"], e["question"], e["answer"], h["hypothesis"],
                       abstention="_abs" in e["question_id"])
        txt = "ERROR"
        for a in range(6):
            try:
                txt = call(p)
                break
            except Exception as ex:  # noqa: BLE001
                txt = f"ERROR {ex}"
                time.sleep(5 * 2 ** a)
        with _lock, open(out, "a") as f:
            f.write(json.dumps({"question_id": h["question_id"], "arm": arm, "question_type": e["question_type"],
                                "judge_raw": txt[:200], "label": "yes" in txt.lower()}) + "\n")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, todo))


# ---------------------------------------------------------------- evidence presence (LLM-free)
_ws = re.compile(r"\s+")


def norm(s):
    return _ws.sub(" ", s.replace("\\n", " ").replace('\\"', '"')).strip().lower()


def found(text, ctx_n, k=60):
    """A message counts as present if any of its non-overlapping 60-char windows (or the whole message, if shorter)
    occurs in the normalised context. Session-date prefixes are not part of the message text."""
    t = norm(text)
    if not t:
        return False
    if len(t) <= k:
        return t in ctx_n
    return any(t[i:i + k] in ctx_n for i in range(0, len(t) - k + 1, k))


def evidence():
    D = data()
    arms = ["vault", "B", "C", "D"]
    out = {"rule": "60-char window of a gold message found in the exact reader context (after the 33,000 cut)",
           "arms": {}}
    rows = []
    for arm in arms:
        ctx = contexts(arm)
        for qid, e in D.items():
            if qid not in ctx or "_abs" in qid:
                continue
            c = norm(ctx[qid])
            sess = dict(zip(e["haystack_session_ids"], e["haystack_sessions"], strict=True))
            gold_s = [sess[s] for s in e["answer_session_ids"] if s in sess]
            s_hit = [any(found(m["content"], c) for m in s) for s in gold_s]
            ans_msgs = [m for s in gold_s for m in s if m.get("has_answer")]
            t_hit = [found(m["content"], c) for m in ans_msgs]
            rows.append({"arm": arm, "question_id": qid, "type": e["question_type"],
                         "session_any": any(s_hit), "session_all": bool(s_hit) and all(s_hit),
                         "turn_any": any(t_hit), "turn_all": bool(t_hit) and all(t_hit), "n_answer_msgs": len(t_hit)})
    (RES / "evidence_rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        if not rs:
            continue
        agg = {k: round(100 * statistics.mean(r[k] for r in rs), 1) for k in
               ("session_any", "session_all", "turn_any", "turn_all")}
        agg["n"] = len(rs)
        agg["by_type"] = {}
        for t in sorted({r["type"] for r in rs}):
            tr = [r for r in rs if r["type"] == t]
            agg["by_type"][t] = {"n": len(tr), "turn_any": round(100 * statistics.mean(r["turn_any"] for r in tr), 1),
                                 "session_any": round(100 * statistics.mean(r["session_any"] for r in tr), 1)}
        out["arms"][arm] = agg
    # paired yantrikdb arm vs vault on turn_any (wins/losses, exact two-sided sign test)
    from math import comb
    v = {r["question_id"]: r for r in rows if r["arm"] == "vault"}
    out["paired_vs_vault"] = {}
    for arm in ("B", "C", "D"):
        for k in ("turn_any", "session_any"):
            w = sum(1 for r in rows if r["arm"] == arm and r["question_id"] in v and r[k] and not v[r["question_id"]][k])
            lo = sum(1 for r in rows if r["arm"] == arm and r["question_id"] in v and not r[k] and v[r["question_id"]][k])
            n = w + lo
            p = min(1.0, 2 * sum(comb(n, i) for i in range(0, min(w, lo) + 1)) / 2 ** n) if n else 1.0
            out["paired_vs_vault"].setdefault(arm, {})[k] = {"wins": w, "losses": lo, "p_sign": round(p, 6)}
    (RES / "evidence.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


# ---------------------------------------------------------------- stats
def boot(vals):
    rng = random.Random(SEED)
    n = len(vals)
    ms = sorted(statistics.mean(vals[rng.randrange(n)] for _ in range(n)) for _ in range(N_BOOT))
    return [round(100 * ms[int(0.025 * N_BOOT)], 1), round(100 * ms[int(0.975 * N_BOOT) - 1], 1)]


def stats():
    D = data()
    out = {"seed": SEED, "n_boot": N_BOOT, "arms": {}, "diffs": {}}
    arms = [a for a in ("vault", "B", "C", "D") if (RES / f"hyp_{a}.jsonl").exists()]
    for which in ("haiku", "gpt"):
        L = {a: {r["question_id"]: float(r["label"]) for r in jl(RES / f"judge_{which}_{a}.jsonl")
                 if not r["judge_raw"].startswith("ERROR")} for a in arms}
        for a in arms:
            if not L[a]:
                continue
            vals = list(L[a].values())
            bt = {}
            for t in sorted({D[q]["question_type"] for q in L[a]}):
                tv = [L[a][q] for q in L[a] if D[q]["question_type"] == t]
                bt[t] = {"n": len(tv), "acc": round(100 * statistics.mean(tv), 1)}
            out["arms"].setdefault(which, {})[a] = {"n": len(vals), "acc": round(100 * statistics.mean(vals), 1),
                                                     "ci95": boot(vals), "by_type": bt}
            if a != "vault" and L.get("vault"):
                common = sorted(set(L[a]) & set(L["vault"]))
                d = [L[a][q] - L["vault"][q] for q in common]
                out["diffs"].setdefault(which, {})[a] = {"n": len(common), "diff": round(100 * statistics.mean(d), 1),
                                                         "ci95": boot(d), "better": sum(x > 0 for x in d),
                                                         "worse": sum(x < 0 for x in d)}
    (RES / "summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "one":
        one(rest[0], rest[1])
    elif cmd == "cap":
        cap(rest[0], *(int(x) for x in rest[1:]))
    elif cmd == "read":
        read(rest[0], *(int(x) for x in rest[1:]))
    elif cmd == "judge":
        judge(rest[0], rest[1], *(int(x) for x in rest[2:]))
    elif cmd == "evidence":
        evidence()
    elif cmd == "stats":
        stats()
