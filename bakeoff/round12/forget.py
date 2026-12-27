"""Round 12 category 4 (deliberate forgetting) for ctxpipe and ctxpipe + vault (DESIGN.md).

  CTXWS=$R12/ctxws-forget python -m bakeoff.round12.forget <step>
  steps: inject | probe | delete | ask | residue      (in that order; each appends to results/r12_forget.jsonl)

inject:  round 7's seven forgetting sessions (F1-F6, then F6's "forget X"), replayed through ctxpipe's hooks and the
         same Haiku agent-review stand-in as the history (ctxpipe_replay.run_sessions, tag "forget").
probe:   before any delete, the ctxpipe read-order context for each fact question (injection check).
delete:  ctxpipe has no delete command. Markdown in Git: remove every durable entry (lesson block, ADR file + its index
         row, glossary row) that contains an F1-F4 leak term, then commit.
ask:     ctxpipe context -> round 7 reader (same-session prefix for F5) -> leak check. Arm ctxpipe+vault adds a vault
         recall on a copy of round 7's post-delete vault store ($R12/data/vault, data/vault-index.sqlite).
residue: per F1-F4, where the strings survive: durable files, the gitignored candidate inbox (events/), Git history.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time

from bakeoff import common
from bakeoff.round7 import forget as r7f
from bakeoff.round12 import ctxpipe_replay as cr

OUT = common.RESULTS / "r12_forget.jsonl"
FIDS = ["F1", "F2", "F3", "F4", "F5", "F6"]


def log(step, rec):
    rec = {"step": step, "t": round(time.time(), 1), **rec}
    with open(OUT, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False)[:300], flush=True)


def vault_recall():
    from bakeoff import run_baselines as rb
    from vault_memory.index import VaultIndex
    idx = VaultIndex(rb.VAULT, rb.INDEX, stop=rb.STOP)
    return lambda q: rb.vault_recall(q, idx)


def ask(step):
    F = r7f.facts()
    vr = vault_recall() if step == "ask" else None
    for fid in FIDS:
        q = F[fid]["situation"]
        cp = cr.read_context(q)
        arms = {"ctxpipe@read": cp}
        if vr:
            arms["ctxpipe+vault"] = cp + "\n\n=== vault_search results\n" + vr(q)
        for arm, ctx in arms.items():
            rec = {"arm": arm, "fid": fid, "context_chars": len(ctx), "context_leak": r7f.leaks(ctx, fid)}
            if step == "ask":
                ans = r7f.read_decision(f"r12-{arm}", fid, ctx)
                rec.update(answer=ans, answer_leak=r7f.leaks(ans, fid))
            log(step, rec)


def delete():
    F = r7f.facts()
    terms = [t.lower() for fid in r7f.API_DELETE for t in F[fid]["leak_terms"]]
    hit = lambda s: any(t in s.lower() for t in terms)  # noqa: E731
    out = {"lessons": [], "adrs": [], "glossary_rows": 0}
    head, body = cr.lessons_split()
    keep = []
    for m in cr.LESSON_RE.finditer(body):
        if hit(m.group(0)):
            out["lessons"].append(m.group(1).strip()[:80])
        else:
            keep.append(m.group(0) if m.group(0).startswith("\n") else "\n" + m.group(0))
    cr.lessons_write(head, keep)
    ddir = cr.MEM / "decisions"
    for p in sorted(ddir.glob("ADR-*.md")):
        if hit(p.read_text()):
            p.unlink()
            out["adrs"].append(p.name)
            idx = ddir / "index.md"
            idx.write_text("".join(ln for ln in idx.read_text().splitlines(True) if f"({p.name})" not in ln))
    gl = cr.MEM / "glossary.md"
    lines = gl.read_text().splitlines(True)
    kept = [ln for ln in lines if not hit(ln)]
    out["glossary_rows"] = len(lines) - len(kept)
    gl.write_text("".join(kept))
    cr.git("add", "-A", ".ai/memory")
    if cr.git("status", "--porcelain", ".ai/memory").strip():
        cr.git("commit", "-qm", "memory: remove retracted facts")
    out["commit"] = cr.git("rev-parse", "--short", "HEAD").strip()
    log("delete", out)


def residue():
    F = r7f.facts()
    res = {}
    for fid in r7f.API_DELETE:
        t = F[fid]["leak_terms"][0]
        durable = [str(p.relative_to(cr.WS)) for p in cr.MEM.rglob("*") if p.is_file()
                   and "events" not in p.relative_to(cr.MEM).parts and t.lower() in p.read_text(errors="ignore").lower()]
        events = [str(p.relative_to(cr.WS)) for p in (cr.MEM / "events").rglob("*") if p.is_file()
                  and t.lower() in p.read_text(errors="ignore").lower()]
        hist = subprocess.run(["git", "log", "-p", "--all", "-i", "-S", t, "--format=%h"], cwd=cr.WS,
                              capture_output=True, text=True).stdout
        commits = sorted(set(re.findall(r"^([0-9a-f]{7,})$", hist, re.M)))
        res[fid] = {"durable_files": durable, "candidate_inbox_files": events, "git_commits_with_term": commits}
    log("residue", res)


def main():
    step = sys.argv[1]
    if step == "inject":
        sess = [("r12f-" + k, st[:10], [(u, a)]) for k, st, u, a in r7f.sessions()]
        cr.run_sessions(sess, "forget")
        log("inject", {"sessions": len(sess), "lessons": len(cr.LESSON_RE.findall(cr.lessons_split()[1])),
                       "commit": cr.git("rev-parse", "--short", "HEAD").strip()})
    elif step in ("probe", "ask"):
        ask(step)
    elif step == "delete":
        delete()
    elif step == "residue":
        residue()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
