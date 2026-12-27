"""Round 12: replay the round 7 history through ctxpipe local memory (npm ctxpipe 0.5.1), session by session.

  python -m bakeoff.round12.ctxpipe_replay replay [--dry]   # round 7 corpus (corpus/replay_items.json), resume-safe
  python -m bakeoff.round12.ctxpipe_replay forget <step>    # category 4 (inject | delete), see forget.py in round 7
  python -m bakeoff.round12.ctxpipe_replay context <out.jsonl>   # read-order context per scenario (reader input)

ctxpipe has no Hermes hook, so this script plays the host (Claude Code) for ctxpipe's shipped hook entry points,
exactly as `ctxpipe memory init --agents claude` wires them in .claude/settings.json:

  UserPromptSubmit  ->  ctxpipe memory capture observe  --host claude --event UserPromptSubmit   (stdin: {prompt})
  Stop              ->  ctxpipe memory capture finalize --host claude --event Stop   (stdin: {last_assistant_message})

Every call runs the installed CLI (`node $CTXPIPE_BIN ...`) under sandbox-exec (no network except loopback, no
writes outside the round directory). When the Stop hook returns {"decision": "block", "reason": ...}, Claude Code
would start a follow-up agent turn with that reason. Here that turn is the pre-registered agent-review stand-in:
one call to the round's Haiku (local subscription proxy) with the project rule and capture skills that
`memory init` installed (.claude/rules/ai-memory.md, .claude/skills/capture-*/SKILL.md, read from the workspace),
the exchange that produced the candidates, and the current durable memory files. Haiku cannot run tools here, so
it returns its file edits and its promote/dismiss decisions as JSON. The script applies the edits in ctxpipe's own
Markdown formats, closes every listed candidate with `ctxpipe memory capture promote|dismiss <id>`, and commits
the memory change (ctxpipe: "commit memory with the work"). Candidates the reviewer does not close stay surfaced,
as they would in the real flow (ctxpipe never re-injects a surfaced id).

Notes (round 7's explicit "remember this" records written by the old memory tool) are replayed as one Stop with
the note as the agent's last message: no user prompt, since the agent wrote them.
After the corpus, the hook is drained: empty Stop payloads until no never-shown candidate is left.

Everything written here quotes the owner's history: the workspace ($CTXWS) and logs stay under the round dir.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from bakeoff import common

R12 = Path(os.environ["R12"])
WS = Path(os.environ["CTXWS"])
BIN = os.environ["CTXPIPE_BIN"]
SB = ["sandbox-exec", "-f", str(R12 / "scripts" / "sandbox.sb"), "-D", f"SANDBOX_ROOT={R12}"]
MEM = WS / ".ai" / "memory"
LOG = R12 / "results" / "ctxpipe_replay_log.jsonl"
STATE = R12 / "results" / "ctxpipe_replay_state.json"
USER = common.USER_LABEL
TURN_CAP = 4000  # chars of each side of the exchange shown to the reviewer


# ------------------------------------------------------------------------------------------------ ctxpipe CLI
def cli(args, payload=None, cwd=WS):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "OPENAI_", "CLAUDE_"))}
    env["HOME"] = str(R12 / "fakehome")
    r = subprocess.run(SB + ["node", BIN, *args], input=json.dumps(payload) if payload is not None else "",
                       capture_output=True, text=True, cwd=cwd, env=env, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"ctxpipe {' '.join(args)} rc={r.returncode}: {r.stderr[:300]}")
    return r.stdout.strip()


def observe(sid, prompt):
    cli(["memory", "capture", "observe", "--host", "claude", "--event", "UserPromptSubmit"],
        {"session_id": sid, "cwd": str(WS), "prompt": prompt})


def finalize(sid, last):
    out = cli(["memory", "capture", "finalize", "--host", "claude", "--event", "Stop"],
              {"session_id": sid, "cwd": str(WS), "last_assistant_message": last, "stop_hook_active": False})
    try:
        return json.loads(out or "{}")
    except json.JSONDecodeError:
        return {}


def git(*a):
    return subprocess.run(["git", *a], cwd=WS, capture_output=True, text=True, check=False).stdout


# ------------------------------------------------------------------------------------------------ memory files
LESSON_RE = re.compile(r"^### (.+?)\n(.*?)(?=^### |\Z)", re.M | re.S)


def lessons_split():
    t = (MEM / "lessons-learned.md").read_text()
    head, sep, body = t.partition("## Entries\n")
    return head + sep, body


def lessons_write(head, entries):
    (MEM / "lessons-learned.md").write_text(head + "".join(entries))


def lesson_md(e, date):
    return (f"\n### {e['title'].strip()}\n- **Rule:** {e['rule'].strip()}\n- **Category:** "
            f"{e.get('category') or 'convention'}\n- **Date:** {date}\n- **Source:** {e.get('source') or 'session'}\n")


def apply_edits(j, date):
    """Apply the reviewer's edits in ctxpipe's own Markdown formats (seed.js templates). Returns op counts."""
    n = {"lessons_add": 0, "lessons_replace": 0, "lessons_remove": 0, "decisions_add": 0, "glossary_add": 0,
         "missing_target": 0}
    head, body = lessons_split()
    entries = [m.group(0) for m in LESSON_RE.finditer(body)]
    titles = [m.group(1).strip().lower() for m in LESSON_RE.finditer(body)]
    for old in j.get("lessons_remove") or []:
        k = str(old).strip().lower()
        if k in titles:
            i = titles.index(k)
            entries.pop(i), titles.pop(i)
            n["lessons_remove"] += 1
        else:
            n["missing_target"] += 1
    for e in j.get("lessons_replace") or []:
        k = str(e.get("old_title", "")).strip().lower()
        if k in titles and e.get("title") and e.get("rule"):
            i = titles.index(k)
            entries[i] = lesson_md(e, date)
            titles[i] = e["title"].strip().lower()
            n["lessons_replace"] += 1
        elif e.get("title") and e.get("rule"):
            entries.append(lesson_md(e, date))
            titles.append(e["title"].strip().lower())
            n["missing_target"] += 1
    for e in j.get("lessons_add") or []:
        if e.get("title") and e.get("rule"):
            entries.append(lesson_md(e, date))
            titles.append(e["title"].strip().lower())
            n["lessons_add"] += 1
    lessons_write(head, [x if x.startswith("\n") else "\n" + x for x in entries])
    ddir = MEM / "decisions"
    for e in j.get("decisions_add") or []:
        if not (e.get("title") and e.get("decision")):
            continue
        num = 1 + max([int(m.group(1)) for p in ddir.glob("ADR-*.md") if (m := re.match(r"ADR-(\d+)", p.name))] or [0])
        slug = re.sub(r"[^a-z0-9]+", "-", e["title"].lower()).strip("-")[:50] or "decision"
        name = f"ADR-{num:03d}-{slug}.md"
        (ddir / name).write_text(f"# ADR-{num:03d}: {e['title'].strip()}\n\nStatus: Accepted | Date: {date} | Tags: "
                                 f"{e.get('tags') or ''}\n\n## Context\n\n{e.get('context') or ''}\n\n## Decision\n\n"
                                 f"{e['decision']}\n\n## Consequences\n\n{e.get('consequences') or ''}\n")
        idx = ddir / "index.md"
        idx.write_text(idx.read_text().rstrip("\n") + f"\n| [ADR-{num:03d}]({name}) | {e['title'].strip()} | Accepted |\n")
        n["decisions_add"] += 1
    gl = MEM / "glossary.md"
    for e in j.get("glossary_add") or []:
        if e.get("term") and e.get("definition"):
            gl.write_text(gl.read_text().rstrip("\n") + f"\n| {e['term'].strip()} | {e['definition'].strip()} |\n")
            n["glossary_add"] += 1
    return n


def durable_text():
    """Every durable memory file (events/ excluded), for the reviewer and for stage-1 store dumps."""
    out = []
    for p in sorted(MEM.rglob("*.md")):
        if "events" in p.relative_to(MEM).parts:
            continue
        out.append(f"=== .ai/memory/{p.relative_to(MEM)}\n{p.read_text()}")
    return "\n\n".join(out)


# ------------------------------------------------------------------------------------------------ reviewer
def installed_instructions():
    parts = [(WS / ".claude/rules/ai-memory.md").read_text()]
    for s in ("capture-lesson", "capture-decision", "capture-adr", "capture-glossary"):
        parts.append((WS / f".claude/skills/{s}/SKILL.md").read_text())
    return "\n\n---\n\n".join(parts)


REVIEW_SYSTEM = """You are the coding agent working in this repository for {user} (as Claude Code would be). The \
repository uses ctxpipe local memory. These are the project rule and the capture skills installed in it:

{instructions}

In this harness you cannot run tools. Instead of editing files and running the promote/dismiss commands yourself, \
reply with ONLY one JSON object describing the edits and the candidate decisions:
{{"close": [{{"id": "<candidateId>", "action": "promote" | "dismiss"}}],
 "lessons_add": [{{"title": "...", "rule": "...", "category": "convention|correction|workflow", "source": "session|user|PR"}}],
 "lessons_replace": [{{"old_title": "<exact existing ### title>", "title": "...", "rule": "...", "category": "...", "source": "..."}}],
 "lessons_remove": ["<exact existing ### title>"],
 "decisions_add": [{{"title": "...", "context": "...", "decision": "...", "consequences": "...", "tags": "..."}}],
 "glossary_add": [{{"term": "...", "definition": "..."}}],
 "reply": "<the one short sentence for {user}, or empty>"}}
Use empty lists where nothing applies. Close every candidate id listed in the hook message."""

REVIEW_USER = """Today is {date}. The exchange that just ended in this session:

{user}: {prompt}

You (agent): {answer}

Current durable memory (.ai/memory, events/ excluded):
{memory}

The Stop hook returned this follow-up:
{reason}"""


def review(reason, prompt, answer, date, client):
    msg = REVIEW_USER.format(date=date, user=USER, prompt=(prompt or "(no user message)")[:TURN_CAP],
                             answer=(answer or "")[:TURN_CAP], memory=durable_text(), reason=reason)
    sysmsg = REVIEW_SYSTEM.format(user=USER, instructions=installed_instructions())
    last = ""
    for _ in range(3):
        r = client.chat.completions.create(model=common.MODEL, messages=[
            {"role": "system", "content": sysmsg}, {"role": "user", "content": msg}])
        last = r.choices[0].message.content or ""
        m = re.search(r"\{.*\}", last, re.S)
        try:
            return json.loads(m.group(0)), len(msg) + len(sysmsg)
        except Exception:  # noqa: BLE001 - retried, then recorded
            continue
    return {"_bad_json": last[:300]}, len(msg) + len(sysmsg)


def handle_stop(out, sid, prompt, answer, date, client, rec, dry):
    reason = out.get("reason") if out.get("decision") == "block" else None
    if not reason:
        return
    ids = re.findall(r"^\d+\. \[(\w+)\] ([0-9a-f]{16}) ", reason, re.M)
    rec["surfaced"] = rec.get("surfaced", 0) + len(ids)
    rec["surfaced_kinds"] = [k for k, _ in ids]
    if dry:
        return
    j, chars = review(reason, prompt, answer, date, client)
    rec["review_chars"] = chars
    if "_bad_json" in j:
        rec["bad_json"] = True
        return
    ops = apply_edits(j, date)
    rec["ops"] = ops
    listed = {i for _, i in ids}
    pro = [c["id"] for c in j.get("close") or [] if c.get("action") == "promote" and c.get("id") in listed]
    dis = [c["id"] for c in j.get("close") or [] if c.get("action") == "dismiss" and c.get("id") in listed]
    if pro:
        cli(["memory", "capture", "promote", *pro])
    if dis:
        cli(["memory", "capture", "dismiss", *dis])
    rec.update(promoted=len(pro), dismissed=len(dis), unclosed=len(listed - set(pro) - set(dis)))
    git("add", "-A", ".ai/memory")
    if git("status", "--porcelain", ".ai/memory").strip():
        git("commit", "-qm", f"memory: {date} {sid[:24]}")
        rec["commit"] = git("rev-parse", "--short", "HEAD").strip()


# ------------------------------------------------------------------------------------------------ replay
def sessions_from_items(items):
    """[(sid, date, [(prompt, answer)])] in corpus order."""
    out = []
    for it in items:
        sid = "r12-" + hashlib.sha256(f"{it['doc']}|{it['ts']}".encode()).hexdigest()[:16]
        date = it["date"][:10]
        if it["type"] == "note":
            out.append((sid, date, [(None, it["content"])]))
        else:
            out.append((sid, date, [(t.get("user") or None, t.get("assistant") or "") for t in it["turns"]]))
    return out


def run_sessions(sessions, tag, dry=False):
    st = json.load(open(STATE)) if STATE.exists() else {}
    done = st.get(tag, 0)
    client = None if dry else common.llm_client(f"ctxpipe-review-{tag}")
    for k in range(done, len(sessions)):
        sid, date, turns = sessions[k]
        t0 = time.time()
        for ti, (prompt, answer) in enumerate(turns):
            rec = {"tag": tag, "k": k, "turn": ti, "date": date}
            if prompt:
                observe(sid, prompt)
            out = finalize(sid, answer or "")
            handle_stop(out, sid, prompt, answer, date, client, rec, dry)
            if len(rec) > 4:
                rec["secs"] = round(time.time() - t0, 1)
                with open(LOG, "a") as f:
                    f.write(json.dumps(rec) + "\n")
        st[tag] = k + 1
        STATE.write_text(json.dumps(st))
        if k % 20 == 0:
            print(f"{tag} {k + 1}/{len(sessions)}", flush=True)
    # drain: empty Stops until no never-shown candidate remains (a later session's Stop would surface them)
    for _ in range(200):
        rec = {"tag": tag + "-drain", "k": -1, "turn": 0, "date": sessions[-1][1]}
        out = finalize("r12-drain", "")
        if out.get("decision") != "block":
            break
        handle_stop(out, "r12-drain", None, "(end of history: no new exchange)", sessions[-1][1], client, rec, dry)
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")


# ------------------------------------------------------------------------------------------------ reading
def read_context(situation):
    """The ctxpipe rule's read order (.claude/rules/ai-memory.md): README, index, lessons-learned, decisions/index,
    then ONE ADR when the task touches it (the ADR with most situation keywords, as `rg -i` would rank by matches),
    plus the glossary rows that match (recall step). events/ is never read."""
    from bakeoff.run_baselines import STOP
    from vault_memory.index import keywords
    kws = [k.lower() for k in keywords(situation, STOP)]
    parts = []
    for rel in ("README.md", "index.md", "lessons-learned.md", "decisions/index.md"):
        parts.append(f"=== .ai/memory/{rel}\n{(MEM / rel).read_text()}")
    best, score = None, 0
    for p in sorted((MEM / "decisions").glob("ADR-*.md")):
        t = p.read_text().lower()
        s = sum(t.count(k) for k in kws)
        if s > score:
            best, score = p, s
    if best:
        parts.append(f"=== .ai/memory/decisions/{best.name}\n{best.read_text()}")
    rows = [ln for ln in (MEM / "glossary.md").read_text().splitlines()[3:] if any(k in ln.lower() for k in kws)]
    if rows:
        parts.append("=== .ai/memory/glossary.md (matching rows)\n" + "\n".join(rows))
    return "\n\n".join(parts)


def main():
    cmd = sys.argv[1]
    if cmd == "replay":
        items = json.load(open(common.ROOT / "corpus" / "replay_items.json"))
        dry = "--dry" in sys.argv
        run_sessions(sessions_from_items(items), "dry" if dry else "main", dry=dry)
    elif cmd == "context":
        S = json.load(open(os.environ["R7_SCENARIOS"]))["scenarios"]
        with open(sys.argv[2], "w") as f:
            for s in S:
                f.write(json.dumps({"qid": s["id"], "context": read_context(s["situation"])}, ensure_ascii=False) + "\n")
    elif cmd == "dump":
        Path(sys.argv[2]).write_text(durable_text())
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
