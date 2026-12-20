"""Read finished Hermes sessions from the session database (state.db), read-only.

The schema is Hermes-internal, so every optional column is probed before use; older or newer databases
without `compacted`, `message_uid`, `last_activity_at` or `_compressed_summary` still work.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path

from .scrub import Scrubber

# Kanban tool calls whose arguments carry the outcome of a worker run. Kept in the note.
KANBAN_OUTCOME_TOOLS = ("kanban_complete", "kanban_block", "kanban_request_review", "kanban_comment",
                        "kanban_request_changes")


def connect(db: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{Path(db).expanduser()}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def _cols(con: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def list_sessions(con, since: float, *, exclude_sources: Iterable[str] = (), quiet_secs: float = 0,
                  now: float | None = None) -> list[dict]:
    """Top-level sessions with activity since `since`, skipping excluded sources and still-active ones.

    A session counts as finished when it has ended, or has been idle for at least `quiet_secs`.
    """
    now = time.time() if now is None else now
    cols = _cols(con, "sessions")
    last_expr = "coalesce(last_activity_at, ended_at, started_at)" if "last_activity_at" in cols else \
        "coalesce(ended_at, started_at)"
    title = "title" if "title" in cols else "'' AS title"
    excl = tuple(exclude_sources)
    where = []  # export every session (telegram chats chain via parent_session_id; each is its own note)
    args: list = []
    if excl:
        where.append("source NOT IN ({})".format(",".join("?" * len(excl))))
        args += excl
    where.append(f"{last_expr} > ?")
    args.append(since)
    if "session_key" in cols:
        # guard: не экспортировать сессии чужих профилей (напр. agent google) в vault
        where.append("(session_key IS NULL OR session_key NOT LIKE 'agent:google:%')")
    rows = con.execute(
        f"SELECT id, source, started_at, ended_at, {title}, {last_expr} AS last FROM sessions "
        f"WHERE {' AND '.join(where)} ORDER BY started_at", args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if quiet_secs and d["ended_at"] is None and now - d["last"] < quiet_secs:
            continue  # still active
        out.append(d)
    return out


def messages(con, session_id: str, source: str, scrubber: Scrubber, *, user_label: str = "User",
             assistant_label: str = "Hermes", kanban_label: str = "Kanban dispatcher") -> list[tuple[float, str, str]]:
    """Cleaned (timestamp, speaker, text) turns for one session."""
    cols = _cols(con, "messages")
    sel = ["role", "content", "timestamp"]
    sel += [c if c in cols else f"NULL AS {c}" for c in ("tool_calls", "_compressed_summary", "message_uid")]
    where = "session_id=? AND role IN ('user','assistant')"
    # Canonical history = live rows plus rows compacted out of the live window; other inactive rows are
    # replay copies.
    if "active" in cols:
        where += " AND (active=1" + (" OR compacted=1)" if "compacted" in cols else ")")
    rows = con.execute(f"SELECT {', '.join(sel)} FROM messages WHERE {where} ORDER BY timestamp, id",
                       (session_id,)).fetchall()
    out, seen = [], set()
    for m in rows:
        if m["_compressed_summary"]:
            continue
        uid = m["message_uid"]
        if uid:
            if uid in seen:
                continue
            seen.add(uid)
        raw = m["content"] if isinstance(m["content"], str) else str(m["content"] or "")
        if scrubber.is_compaction(raw):
            continue
        text = scrubber(raw)
        extra = ""
        if m["role"] == "assistant" and m["tool_calls"] and source == "kanban":
            extra = _kanban_outcomes(m["tool_calls"], scrubber)
        body = (text + extra).strip()
        if not body:
            continue
        if m["role"] == "user":
            who = kanban_label if source == "kanban" else user_label
        else:
            who = assistant_label
        out.append((m["timestamp"], who, body))
    return out


def _kanban_outcomes(tool_calls: str, scrubber: Scrubber) -> str:
    extra = ""
    try:
        calls = json.loads(tool_calls)
    except (TypeError, ValueError):
        return ""
    for tc in calls if isinstance(calls, list) else []:
        fn = (tc or {}).get("function") or {}
        name = fn.get("name", "")
        if not any(k in name for k in KANBAN_OUTCOME_TOOLS):
            continue
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            continue
        keep = {k: args[k] for k in ("summary", "reason", "body", "result") if k in args}
        if keep:
            extra += f"\n[{name.split('__')[-1]}] " + scrubber(json.dumps(keep, ensure_ascii=False))
    return extra
