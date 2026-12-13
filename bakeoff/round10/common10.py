"""Round 10: shared pieces (question sets, BM25 ranking, overlay table, context assembly, LLM client).

Environment: R10 (round directory; data/lme/longmemeval_s_cleaned.json inside it), R6 (round 6 directory, for the
official LongMemEval judge source and the GPT judge helper), PROXY (default http://127.0.0.1:8910).
Everything here is frozen in DESIGN.md before any scoring.
"""
import hashlib
import json
import os
import random
import re
import threading
import time
from pathlib import Path

R = Path(os.environ.get("R10", "."))
RES = R / "results"
DATA_PATH = R / "data/lme/longmemeval_s_cleaned.json"
PROXY = os.environ.get("PROXY", "http://127.0.0.1:8910")
BUDGET = 33000
SEED = 6
GUARD_N = 78  # equal to the knowledge-update count
_lock = threading.Lock()

# ---------------------------------------------------------------- data and question sets
_D = None


def data():
    global _D
    if _D is None:
        _D = {e["question_id"]: e for e in json.load(open(DATA_PATH))}
    return _D


def ku_ids():
    return sorted(q for q, e in data().items() if e["question_type"] == "knowledge-update")


def guard_ids():
    pool = sorted(q for q, e in data().items() if e["question_type"] != "knowledge-update")
    return sorted(random.Random(SEED).sample(pool, GUARD_N))


def all_ids():
    return ku_ids() + guard_ids()


def sessions(e):
    """[(index, session_id, date, turns)] in haystack order."""
    return list(zip(range(len(e["haystack_session_ids"])), e["haystack_session_ids"], e["haystack_dates"],
                    e["haystack_sessions"], strict=True))


def chrono(e):
    """Haystack sessions sorted by date (stable on haystack order). LME dates: '2023/05/20 (Sat) 02:21'."""
    return sorted(sessions(e), key=lambda s: (date_key(s[2]), s[0]))


def date_key(d):
    m = re.match(r"(\d{4})/(\d{2})/(\d{2}) \(\w+\) (\d{2}):(\d{2})", d or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0, 0, 0)


def sess_text(turns):  # round 6 lme_run.py, unchanged
    return "".join(f"\n\n{t['role']}: {t['content'].strip()}" for t in turns)


# ---------------------------------------------------------------- extraction input (arms B and C)
USER_CAP, ASSIST_CAP, SESSION_CAP = 3000, 300, 16000


def extract_text(turns):
    """Session text shown to the extractor / the replay agent: user turns up to 3,000 chars each, assistant turns up
    to 300 chars each, whole session up to 16,000 chars."""
    out = []
    for t in turns:
        c = t["content"].strip()
        cap = USER_CAP if t["role"] == "user" else ASSIST_CAP
        out.append(f"{t['role']}: {c[:cap]}{' [...]' if len(c) > cap else ''}")
    s = "\n\n".join(out)
    return s[:SESSION_CAP]


def user_text(turns):
    return "\n".join(t["content"] for t in turns if t["role"] == "user")


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


# Fixed predicate list (pre-registered). Single-valued: one current value per (entity, predicate).
PREDICATES = {
    "rule_or_decision": "a rule, policy or decision the user currently follows or has made",
    "owner": "who owns, runs or is responsible for something",
    "location": "where someone lives or works, or where something is kept, based or held",
    "status": "the current state of a thing, project, habit, membership, job or relationship",
    "preference": "the user's current favourite or preferred choice of something",
    "plan_or_date": "a planned event, appointment, deadline or the date/time something is scheduled",
    "quantity": "a current count, amount, total, price, score, time or personal record",
    "item_in_use": "the specific device, product, vehicle, service, app or brand currently used",
}

# Explicit state-change phrases (pre-registered). Arm B: only sessions whose user turns match are sent to the
# extractor, and a row is kept only if its quoted change phrase is verbatim in the session and matches this pattern.
CHANGE_RE = re.compile(
    r"\b(now|no longer|not any ?more|any ?more|switched|switching|switch(?:ed)? (?:to|from|over)|changed|"
    r"changing|moved|moving|upgraded|downgraded|replaced|instead|used to|these days|nowadays|"
    r"recently (?:started|got|bought|moved|switched|changed|upgraded|joined|left|sold|finished|began)|"
    r"just (?:got|bought|moved|switched|started|finished|upgraded|joined|left|sold|changed|began|hit|reached|set)|"
    r"new (?:job|record|personal best|address|apartment|house|home|car|phone|role|position)|"
    r"stopped|quit|started|increased|decreased|went up|went down|up to|down to|from \S+ to|"
    r"added|gained|lost|sold|bought|got rid of|dropped|raised|lowered|improved|beat|broke|renewed|cancell?ed|"
    r"joined|left|finished|completed)\b", re.I)


# ---------------------------------------------------------------- overlay table
ENT_DROP = re.compile(r"^(?:my|the|a|an|user'?s?|users|our|his|her|their)\s+")
WORD = re.compile(r"[a-z0-9]+")
ENT_STOP = {"the", "and", "for", "with", "user", "users", "my", "of", "to", "in", "on", "at", "a", "an", "s"}


def norm_entity(s):
    s = re.sub(r"[^a-z0-9' ]+", " ", (s or "").lower()).strip()
    prev = None
    while prev != s:
        prev, s = s, ENT_DROP.sub("", s).strip()
    return " ".join(s.split())


def norm_value(s):
    return " ".join(re.sub(r"[^a-z0-9.:/ ]+", " ", (s or "").lower()).split())


def entity_words(ent):
    return [w for w in WORD.findall(norm_entity(ent)) if len(w) >= 3 and w not in ENT_STOP]


class Overlay:
    """Derived current-value table. Rows are applied in session-date order; one value per (entity, predicate):
    a row with a different value closes the open one; the same value (normalised) is a no-op."""

    def __init__(self):
        self.rows = []  # dicts: entity, predicate, value, source, date, closed_by (row index or None), change(bool)
        self.open = {}  # key -> row index

    def key(self, ent, pred):
        return (norm_entity(ent), pred)

    def write(self, ent, pred, value, source, date, change=False):
        if pred not in PREDICATES or not norm_entity(ent) or not norm_value(value):
            return None
        k = self.key(ent, pred)
        cur = self.open.get(k)
        if cur is not None and norm_value(self.rows[cur]["value"]) == norm_value(value):
            return None
        i = len(self.rows)
        self.rows.append({"entity": ent.strip(), "predicate": pred, "value": value.strip(), "source": source,
                          "date": date, "closed_by": None, "change": bool(change), "key": list(k)})
        if cur is not None:
            self.rows[cur]["closed_by"] = i
        self.open[k] = i
        return i

    def current(self):
        return [self.rows[i] for i in self.open.values()]

    def changed_keys(self):
        """Keys whose value is known to have changed: two or more rows, or a single row recorded from an explicit
        state-change statement (arm B rows, oracle rows)."""
        n = {}
        for r in self.rows:
            n[tuple(r["key"])] = n.get(tuple(r["key"]), 0) + 1
        return {k for k, i in self.open.items() if n[k] >= 2 or self.rows[i]["change"]}

    def dump(self):
        return self.rows

    @classmethod
    def load(cls, rows):
        o = cls()
        o.rows = rows
        o.open = {tuple(r["key"]): i for i, r in enumerate(rows) if r["closed_by"] is None}
        return o


NOTE_CAP = 5


def overlay_notes(ov, sid, sdate, stext, date_of):
    """Trigger rule (pre-registered, identical for arms B, C and D). For hit session S, every changed key whose
    current row comes from a later session T fires when (1) S is the source of an older row of that key, or (2) the
    text of S contains every content word of the key's entity. Returns [(note, T)], newest first, at most NOTE_CAP."""
    low = stext.lower()
    toks = set(WORD.findall(low))
    out = []
    changed = ov.changed_keys()
    for k in changed:
        cur = ov.rows[ov.open[k]]
        if cur["source"] == sid or date_key(date_of[cur["source"]]) <= date_key(sdate):
            continue
        older = any(r["source"] == sid for r in ov.rows if tuple(r["key"]) == k and r["closed_by"] is not None)
        words = entity_words(cur["entity"])
        mention = bool(words) and all(w in toks for w in words)
        if older or mention:
            out.append((cur, "source" if older else "mention"))
    out.sort(key=lambda x: date_key(date_of[x[0]["source"]]), reverse=True)
    res = []
    for cur, why in out[:NOTE_CAP]:
        d = date_of[cur["source"]]
        note = (f"\n\n[Current-value overlay: {cur['entity']} / {cur['predicate']} was updated to \"{cur['value']}\" "
                f"in the session dated {d}. The value stated in this session is superseded.]")
        res.append((note, cur["source"], why))
    return res


# ---------------------------------------------------------------- BM25 ranking (round 6 rank_vault, current main)
def rank_vault(e, tmp):
    from vault_memory.index import VaultIndex
    root = tmp / "vault"
    for i, _sid, d, s in sessions(e):
        first = next((t["content"] for t in s if t["role"] == "user"), "")[:60].replace('"', "'").replace("\n", " ")
        p = root / f"s{i:03d}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f'---\ntitle: "{first}"\ndate: {d}\n---\n\n# {first}\n{sess_text(s)}\n')
    idx = VaultIndex(root, tmp / "vault.sqlite")
    idx.update()
    hits = idx.search(e["question"], k=len(e["haystack_session_ids"]), chars=200)
    ids = e["haystack_session_ids"]
    return [ids[int(Path(h["path"]).stem[1:])] for h in hits]


def assemble(e, ranked, ov=None):
    """Arm A (ov=None): round 6's history() unchanged. Arms B/C/D: same walk over the BM25 ranking; when a picked
    session fires overlay notes, the notes are appended to its block and the newer source sessions are taken next
    (if not already in). Same 33,000-char budget, notes included. Shown in date order, official LME format."""
    by = {sid: (d, s) for _, sid, d, s in sessions(e)}
    date_of = {sid: d for sid, (d, _) in by.items()}
    queue = list(ranked)
    picked, used, seen, fired = [], 0, set(), []
    while queue and used < BUDGET:
        sid = queue.pop(0)
        if sid in seen:
            continue
        seen.add(sid)
        d, s = by[sid]
        block = sess_text(s)
        pulls = []
        if ov is not None:
            for note, t, why in overlay_notes(ov, sid, d, block, date_of):
                block += note
                fired.append({"hit": sid, "pulled": t, "why": why})
                if t not in seen:
                    pulls.append(t)
        picked.append((d, sid, block[: BUDGET - used]))
        used += len(block)
        queue = pulls + [q for q in queue if q not in pulls]
    picked.sort(key=lambda x: date_key(x[0]))
    ctx = "".join(f"\n### Session {i}:\nSession Date: {d}\nSession Content:\n{b}\n" for i, (d, _, b) in
                  enumerate(picked, 1))
    return ctx, [p[1] for p in picked], fired


# ---------------------------------------------------------------- LLM client (subscription Haiku via local proxy)
def client(tag):
    import openai
    return openai.OpenAI(base_url=f"{PROXY}/{tag}/v1", api_key="local-subscription-proxy", timeout=900)


def append(path, rec):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")


def jsonl(path):
    """UTF-8 JSONL; split on \\n only (LME text can hold U+2028); an incomplete final record is skipped."""
    p = Path(path)
    if not p.exists():
        return []
    out = []
    lines = p.read_text().split("\n")
    for i, ln in enumerate(lines):
        if not ln.strip():
            continue
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            if i < len(lines) - 2:
                raise
    return out


STOP_FILE = R / "results/STOP"


def check_stop():
    if STOP_FILE.exists():
        raise SystemExit(f"STOP file present: {STOP_FILE.read_text()[:200]}")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")
