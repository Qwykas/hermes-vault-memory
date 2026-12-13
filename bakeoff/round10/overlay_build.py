"""Round 10 overlay builders. Each writes per-question overlay tables to results/overlay/<arm>.jsonl.

  python -I overlay_build.py rank                    # BM25 ranking per question (shared by every arm), no LLM
  python -I overlay_build.py backfill [workers]      # arm B: narrow backfill extraction (Haiku), then tables
  python -I overlay_build.py replay [workers]        # arm C: decision-time write, simulated by chronological replay
  python -I overlay_build.py oracle                  # arm D: gold current values (knowledge-update only), no LLM
  python -I overlay_build.py estimate                # call-count estimate for B and C, no LLM

Resumable: every LLM result is appended as it lands and skipped on restart. A results/STOP file halts new calls.
"""
import json
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common10 as c  # noqa: E402

PRED_LIST = "\n".join(f"- {k}: {v}" for k, v in c.PREDICATES.items())

B_SYSTEM = "You extract changed facts from one chat session for a memory table. You reply with JSON only."
B_USER = """Below is one past chat session between a user and an assistant, dated {date}.

Extract facts about the user's own life that the user says have CHANGED, using ONLY these predicates:
{preds}

Record a fact ONLY when the user's own words contain an explicit state-change phrase, such as "now", "switched to",
"no longer", "changed to", "just got", "used to", "moved", "added", "upgraded" or "new personal best". Skip any fact without
such a phrase. Skip general knowledge, the assistant's suggestions, hypotheticals and plans the user is only
considering.

For each fact give:
- entity: a short noun phrase for the thing (for example "user's car" or "user's 5K personal best")
- predicate: one of the predicates above
- value: the new current value, short
- previous_value: the old value if the user states it, else ""
- change_phrase: the exact words from the user's message that signal the change, copied verbatim

Return {{"facts": [...]}}. An empty list is the normal answer.

Session:
{text}"""
B_SCHEMA = {"type": "object", "properties": {"facts": {"type": "array", "items": {"type": "object", "properties": {
    "entity": {"type": "string"}, "predicate": {"type": "string", "enum": list(c.PREDICATES)},
    "value": {"type": "string"}, "previous_value": {"type": "string"}, "change_phrase": {"type": "string"}},
    "required": ["entity", "predicate", "value", "change_phrase"]}}}, "required": ["facts"]}

C_SYSTEM = "You are the memory-writing step of a personal assistant."
C_USER = """A chat session with the user (session id {sid}, dated {date}) has just ended. You can see only this session
and the user's current-value memory table below.

Call write_fact once for each fact this session establishes or changes about the user's own current situation, using
ONLY these predicates:
{preds}

When the session updates an entity that is already in the table, reuse its entity string exactly. Skip general
knowledge, the assistant's suggestions, hypotheticals, and facts already in the table with the same value. If nothing
qualifies, call no function.

Current table (entity | predicate | value | since):
{table}

Session:
{text}"""
C_TOOL = {"type": "function", "function": {
    "name": "write_fact",
    "description": "Record the user's current value for (entity, predicate). A new value replaces the old one.",
    "parameters": {"type": "object", "properties": {
        "entity": {"type": "string"}, "predicate": {"type": "string", "enum": list(c.PREDICATES)},
        "value": {"type": "string"}, "source_session_id": {"type": "string"}},
        "required": ["entity", "predicate", "value", "source_session_id"]}}}
C_TABLE_CAP = 150
C_WRITES_CAP = 10


# ------------------------------------------------------------------ ranking
def rank():
    out = c.RES / "ranked.jsonl"
    done = {r["question_id"] for r in c.jsonl(out)}
    (c.R / "tmp").mkdir(exist_ok=True)
    for q in c.all_ids():
        if q in done:
            continue
        tmp = Path(tempfile.mkdtemp(prefix="r10-rank-", dir=str(c.R / "tmp")))
        try:
            ranked = c.rank_vault(c.data()[q], tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        c.append(out, {"question_id": q, "ranked": ranked})
    print("ranked", len(c.jsonl(out)))


# ------------------------------------------------------------------ arm B
def b_jobs():
    jobs = {}
    for q in c.all_ids():
        for _, _sid, d, s in c.sessions(c.data()[q]):
            if not c.CHANGE_RE.search(c.user_text(s)):
                continue
            txt = c.extract_text(s)
            jobs.setdefault(c.sha(txt), (d, txt))
    return jobs


def backfill(workers=6):
    cache = c.RES / "overlay/B_extract.jsonl"
    done = {r["hash"] for r in c.jsonl(cache) if not r.get("error")}
    jobs = b_jobs()
    todo = [(h, d, t) for h, (d, t) in jobs.items() if h not in done]
    print("B extraction jobs", len(jobs), "to do", len(todo), flush=True)

    def run(job):
        c.check_stop()
        h, d, txt = job
        rec = {"hash": h, "ts": c.now()}
        try:
            r = c.client("r10-B-extract").chat.completions.create(
                model="claude-haiku-4-5", max_tokens=1500,
                messages=[{"role": "system", "content": B_SYSTEM},
                          {"role": "user", "content": B_USER.format(date=d, preds=PRED_LIST, text=txt)}],
                response_format={"type": "json_schema", "json_schema": {"name": "facts", "schema": B_SCHEMA}})
            raw = r.choices[0].message.content or ""
            rec["raw"] = raw[:4000]
            rec["facts"] = json.loads(c_strip(raw)).get("facts", [])
        except Exception as ex:  # noqa: BLE001
            rec["error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
        c.append(cache, rec)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, todo))
    b_tables()


def c_strip(s):
    s = s.strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[s.find("{"):]
    return s[s.find("{"): s.rfind("}") + 1] if "{" in s else '{"facts": []}'


def b_tables():
    ext = {r["hash"]: r for r in c.jsonl(c.RES / "overlay/B_extract.jsonl") if not r.get("error")}
    out = c.RES / "overlay/B.jsonl"
    out.unlink(missing_ok=True)
    kept = dropped = missing = 0
    for q in c.all_ids():
        e = c.data()[q]
        ov = c.Overlay()
        for _, sid, d, s in c.chrono(e):
            if not c.CHANGE_RE.search(c.user_text(s)):
                continue
            r = ext.get(c.sha(c.extract_text(s)))
            if r is None:
                missing += 1
                continue
            full = c.user_text(s)
            for f in r.get("facts", []):
                ph = (f.get("change_phrase") or "").strip()
                if ph and ph.lower() in full.lower() and c.CHANGE_RE.search(ph):
                    ov.write(f.get("entity", ""), f.get("predicate", ""), f.get("value", ""), sid, d, change=True)
                    kept += 1
                else:
                    dropped += 1
        c.append(out, {"question_id": q, "rows": ov.dump()})
    print(f"B tables written: facts kept {kept}, dropped (no verbatim change phrase) {dropped}, missing {missing}")


# ------------------------------------------------------------------ arm C
def table_text(ov):
    cur = sorted(ov.current(), key=lambda r: c.date_key(r["date"]))[-C_TABLE_CAP:]
    return "\n".join(f"{r['entity']} | {r['predicate']} | {r['value']} | {r['date']}" for r in cur) or "(empty)"


def replay_one(q):
    """Chronological replay of one question's haystack; state is the per-session write log (resumable)."""
    log = c.RES / "overlay/C_log" / f"{q}.jsonl"
    prior = {r["sid"]: r for r in c.jsonl(log) if not r.get("error")}
    e = c.data()[q]
    ov = c.Overlay()
    for _, sid, d, s in c.chrono(e):
        if sid not in prior:
            c.check_stop()
            rec = {"sid": sid, "ts": c.now()}
            prompt = C_USER.format(sid=sid_alias(e, sid), date=d, preds=PRED_LIST, table=table_text(ov),
                                   text=c.extract_text(s))
            try:
                r = c.client("r10-C-replay").chat.completions.create(
                    model="claude-haiku-4-5", max_tokens=1500, tools=[C_TOOL], tool_choice="auto",
                    messages=[{"role": "system", "content": C_SYSTEM}, {"role": "user", "content": prompt}])
                m = r.choices[0].message
                calls = []
                for tc in (m.tool_calls or [])[:C_WRITES_CAP]:
                    if tc.function.name == "write_fact":
                        try:
                            calls.append(json.loads(tc.function.arguments or "{}"))
                        except json.JSONDecodeError:
                            pass
                rec["writes"] = calls
            except Exception as ex:  # noqa: BLE001
                rec["error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
                c.append(log, rec)
                raise
            c.append(log, rec)
            prior[sid] = rec
        for w in prior[sid].get("writes", []):
            # the source session is the one being replayed (the agent's source_session_id is recorded, not trusted)
            ov.write(w.get("entity", ""), w.get("predicate", ""), w.get("value", ""), sid, d, change=False)
    return q, ov


def sid_alias(e, sid):
    # neutral ids: LME ids contain "answer_", which would leak the gold session
    return f"s{e['haystack_session_ids'].index(sid):03d}"


def replay(workers=6):
    qs = c.all_ids()
    out = c.RES / "overlay/C.jsonl"
    res = {}
    errors = []

    def run(q):
        try:
            return replay_one(q)
        except SystemExit:
            raise
        except Exception as ex:  # noqa: BLE001
            errors.append((q, str(ex)[:200]))
            return q, None

    with ThreadPoolExecutor(workers) as ex:
        for q, ov in ex.map(run, qs):
            if ov is not None:
                res[q] = ov
    if errors:
        print("C replay errors (rerun to resume):", errors[:5], len(errors))
        return
    out.unlink(missing_ok=True)
    for q in qs:
        c.append(out, {"question_id": q, "rows": res[q].dump()})
    print("C tables written", len(res))


# ------------------------------------------------------------------ arm D
def oracle():
    out = c.RES / "overlay/D.jsonl"
    out.unlink(missing_ok=True)
    for q in c.ku_ids():
        e = c.data()[q]
        ov = c.Overlay()
        if "_abs" not in q:
            ans = [(sid, d) for _, sid, d, _ in c.chrono(e) if sid in set(e["answer_session_ids"])]
            for j, (sid, d) in enumerate(ans):
                val = str(e["answer"]) if j == len(ans) - 1 else f"(earlier value, superseded) #{j + 1}"
                ov.write(e["question"], "status", val, sid, d, change=True)
        c.append(out, {"question_id": q, "rows": ov.dump()})
    print("D tables written", len(c.ku_ids()))


def estimate():
    jobs = b_jobs()
    n_sess = sum(len(c.data()[q]["haystack_session_ids"]) for q in c.all_ids())
    chars_b = sum(len(t) for _, t in jobs.values())
    chars_c = sum(len(c.extract_text(s)) for q in c.all_ids() for _, _, _, s in c.sessions(c.data()[q]))
    est = {"questions": len(c.all_ids()), "B_calls": len(jobs), "B_input_chars": chars_b, "C_calls": n_sess,
           "C_input_chars_sessions_only": chars_c}
    print(json.dumps(est, indent=1))
    (c.RES / "estimate.json").write_text(json.dumps(est, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1]
    w = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    {"rank": rank, "backfill": lambda: backfill(w), "replay": lambda: replay(w), "oracle": oracle,
     "estimate": estimate, "b_tables": b_tables}[cmd]()
