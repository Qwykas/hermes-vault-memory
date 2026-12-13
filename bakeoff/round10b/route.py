"""Round 10b, arm E: query routing by question type. No LLM call at store or query time.

  python -I route.py labels            # results/route_labels.json (label, matched cues, LME type) for 156 questions
  python -I route.py contexts          # results/ctx/E.jsonl (same format as round 10's ctx files)
  python -I route.py prefill <run>     # copy arm A's read + both judge records for questions whose E context is
                                       # byte-identical to A's (pre-registered reuse rule, DESIGN.md)

Frozen in DESIGN.md before any reader or judge call for arm E.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round10"))
import common10 as c  # noqa: E402

# ---------------------------------------------------------------- classifier (pre-registered)
STATE_RE = re.compile(r"\b(now|currently|current|latest|still|these days|at the moment)\b", re.I)
PRESENT_RE = re.compile(r"\b(what|where|who)(?:\s+is|'s|\u2019s)\s+my\b", re.I)
_MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December|"
           r"Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?")
HISTORY_RE = re.compile(
    r"\b(before|used to|originally|first|when did|earlier|previously|ago|yesterday|"
    r"last (?:week|month|year|weekend)|"
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)|"
    r"(?:19|20)\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{1,2}(?:st|nd|rd|th))\b", re.I)
# case-sensitive (capitalised month); "May I/we/you" is the modal verb, not the month
MONTH_RE = re.compile(rf"\b(?!May\s+(?:I|we|you)\b)(?:{_MONTHS})(?![A-Za-z])")


def classify(q):
    """HISTORY if any history cue matches; else STATE if a state cue or present-tense "what/where/who is my"
    matches; else HISTORY (default). Returns (label, cues)."""
    hist = [m.group(0) for m in HISTORY_RE.finditer(q)] + [m.group(0) for m in MONTH_RE.finditer(q)]
    if hist:
        return "HISTORY", hist
    state = [m.group(0) for m in STATE_RE.finditer(q)] + [m.group(0) for m in PRESENT_RE.finditer(q)]
    if state:
        return "STATE", state
    return "HISTORY", []


# ---------------------------------------------------------------- grouping rule (pre-registered)
def _kw(question):
    from vault_memory.index import STOP, keywords
    return [k.lower() for k in keywords(question, STOP)]


def _tokens(text):
    from vault_memory.index import TOKEN_RE
    return {t.strip(".-#").lower() for t in TOKEN_RE.findall(text)}


def signature(question_kw, text):
    """Topic key of a hit: the set of the question's keywords (vault index tokenizer and stop list, lower case)
    that occur as tokens in the hit's text."""
    toks = _tokens(text)
    return frozenset(k for k in question_kw if k in toks)


def latest_per_topic(hits, question, text_of, date_of, order_of):
    """Keep only the latest hit per topic key; hits with an empty key are kept as they are. Kept hits stay in their
    original BM25 order. Latest = largest (date, haystack position)."""
    kw = _kw(question)
    best = {}  # topic key -> index into hits
    keys = []
    for i, h in enumerate(hits):
        k = signature(kw, text_of(h))
        keys.append(k)
        if not k:
            continue
        j = best.get(k)
        if j is None or (c.date_key(date_of(h)), order_of(h)) > (c.date_key(date_of(hits[j])), order_of(hits[j])):
            best[k] = i
    kept = [h for i, h in enumerate(hits) if not keys[i] or best[keys[i]] == i]
    return kept, len(hits) - len(kept)


def e_ranking(e, ranked):
    """Arm E ranking for one LME question: A's ranking for HISTORY; latest-per-topic filtered for STATE, falling
    back to A's ranking if the filter leaves nothing."""
    label, cues = classify(e["question"])
    if label == "HISTORY":
        return ranked, label, cues, 0, False
    by = {sid: (i, d, s) for i, sid, d, s in c.sessions(e)}
    kept, dropped = latest_per_topic(ranked, e["question"], lambda h: c.sess_text(by[h][2]),
                                     lambda h: by[h][1], lambda h: by[h][0])
    if not kept:
        return ranked, label, cues, 0, True
    return kept, label, cues, dropped, False


# ---------------------------------------------------------------- jobs
def labels():
    out = {}
    for q in c.all_ids():
        e = c.data()[q]
        lab, cues = classify(e["question"])
        out[q] = {"label": lab, "cues": cues, "question_type": e["question_type"],
                  "set": "knowledge_update" if e["question_type"] == "knowledge-update" else "guard"}
    (c.RES / "route_labels.json").write_text(json.dumps(out, indent=1))
    return out


def contexts():
    rk = {r["question_id"]: r["ranked"] for r in c.jsonl(c.RES / "ranked.jsonl")}
    a = {r["question_id"]: r["context"] for r in c.jsonl(c.RES / "ctx" / "A.jsonl")}
    out = c.RES / "ctx" / "E.jsonl"
    out.unlink(missing_ok=True)
    for q in c.all_ids():
        e = c.data()[q]
        ranking, lab, cues, dropped, fb = e_ranking(e, rk[q])
        ctx, picked, _ = c.assemble(e, ranking)
        c.append(out, {"question_id": q, "context": ctx, "picked": picked, "label": lab, "cues": cues,
                       "dropped_hits": dropped, "fallback": fb, "same_as_A": ctx == a[q]})
    rows = c.jsonl(out)
    print("E contexts", len(rows), "same as A", sum(r["same_as_A"] for r in rows))


def prefill(run):
    """Pre-registered reuse rule: where E's context is byte-identical to A's, E's read and both judge labels for a
    run are A's records for that run (copied, tagged reused_from=A). Only changed contexts are read and judged."""
    same = {r["question_id"] for r in c.jsonl(c.RES / "ctx" / "E.jsonl") if r["same_as_A"]}
    for sub in ("reads", "judge_haiku", "judge_gpt"):
        dst = c.RES / sub / f"E_r{run}.jsonl"
        have = {r["question_id"] for r in c.jsonl(dst)}
        n = 0
        for r in c.jsonl(c.RES / sub / f"A_r{run}.jsonl"):
            bad = r.get("hypothesis", r.get("judge_raw", "")).startswith("ERROR")
            if r["question_id"] in same and r["question_id"] not in have and not bad:
                c.append(dst, dict(r, arm="E", reused_from="A"))
                have.add(r["question_id"])
                n += 1
        print(sub, run, "prefilled", n)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "labels":
        labels()
    elif cmd == "contexts":
        contexts()
    elif cmd == "prefill":
        prefill(int(sys.argv[2]))
