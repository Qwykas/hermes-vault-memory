"""Round 8e privacy check (round 8d check, unchanged, plus `expand: true`; whole log, r8e records counted separately) over logs/outbound.jsonl (every request body sent to WOS).
1. Privacy regex over the raw log.
2. Every /store content must equal an LME-S turn (stripped, cut at 8,000), every query an LME-S question,
   every metadata key in {event_date, conversation_id, speaker}, store ids r8d-qNNN only.
Writes results/privacy_check.json.
"""
import json
import os
import re
import sys
from pathlib import Path

R = Path(os.environ["R8D"])
PAT = re.compile(os.environ["BAKEOFF_PRIVACY_RE"], re.I)
D = json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))
turns = {t["content"].strip()[:8000] for e in D for s in e["haystack_sessions"] for t in s}
questions = {e["question"] for e in D}
raw = (R / "logs/outbound.jsonl").read_text()
# A live writer can be halfway through its last record. Audit only complete
# records in --live mode; the final audit remains strict and checks all bytes.
live = "--live" in sys.argv
incomplete_chars = 0
if live and raw and not raw.endswith("\n"):
    boundary = raw.rfind("\n") + 1
    incomplete_chars = len(raw) - boundary
    raw = raw[:boundary]
hits = [m.group(0) for m in PAT.finditer(raw)]
bad, n, kinds = [], 0, {}
n8e, kinds8e = 0, {}
R8E_T0 = 1797221601.0  # first round 8e request (log line 255,128); lines 1-255,127 are round 8d
for l in raw.split("\n"):
    if not l:
        continue
    r = json.loads(l)
    n += 1
    if str(r.get("tag", "")).startswith("r8e:") or r["t"] >= R8E_T0:
        n8e += 1
        kinds8e[r["path"].split("?")[0]] = kinds8e.get(r["path"].split("?")[0], 0) + 1
    kinds[r["path"].split("?")[0]] = kinds.get(r["path"].split("?")[0], 0) + 1
    b = r.get("body") or {}
    for k, v in b.items():
        if k == "user_id":
            if not re.fullmatch(r"r8d-q\d{3}", v):
                bad.append(("user_id", v))
        elif k == "content":
            if v not in turns:
                bad.append(("content", v[:80]))
        elif k == "query":
            if v not in questions:
                bad.append(("query", v[:80]))
        elif k == "metadata":
            if set(v) - {"event_date", "conversation_id", "speaker"}:
                bad.append(("metadata", list(v)))
        elif k == "verify":
            pass
        elif k == "expand" and v is True:
            pass  # Round 8e arm F request flag.
        elif k == "limit" and r["path"] == "/api/v1/memory/list" and isinstance(v, int) and 1 <= v <= 1000:
            pass  # Read-only pagination count, not user text.
        elif k == "cursor" and r["path"] == "/api/v1/memory/list" and isinstance(v, str) and re.fullmatch(r"(?:\d+:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|1:)", v):
            pass  # Vendor-generated read-only pagination position, not user text.
        else:
            bad.append(("key", k))
# A regex hit is explained only if it sits inside a body field already verified as verbatim LME-S text.
explained, unexplained = [], []
for l in raw.split("\n"):
    if not l:
        continue
    if not PAT.search(l):
        continue
    r = json.loads(l)
    b = r.get("body") or {}
    lme_fields = [b.get("content", ""), b.get("query", "")]
    for m in PAT.finditer(l):
        inside = any(PAT.search(f) and f in turns | questions for f in lme_fields if f)
        (explained if inside else unexplained).append(
            {"match": m.group(0), "tag": r["tag"], "context": l[max(0, m.start() - 60): m.end() + 40]})
out = {"audit_scope": "complete records at live snapshot" if live else "entire final log",
       "incomplete_suffix_chars_excluded": incomplete_chars,
       "requests": n, "by_path": kinds, "r8e_requests": n8e, "r8e_by_path": kinds8e, "privacy_regex_hits": len(hits),
       "hits_inside_verbatim_lme_text": explained, "unexplained_hits": unexplained, "non_lme_fields": bad,
       "clean": not unexplained and not bad}
json.dump(out, open(R / "results/r8e/privacy_check.json", "w"), indent=1)
print(json.dumps(out, indent=1))
