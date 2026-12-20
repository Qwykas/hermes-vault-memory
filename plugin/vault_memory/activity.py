"""Compact view of one day's Hermes sessions, used as material for the nightly digest. No LLM, read-only.

For each session: title, source, vault note path, Kanban outcome lines (complete/block/review) and,
when there is no outcome, the final assistant reply (trimmed). Capped at `cap` characters.
"""
from __future__ import annotations

import datetime as dt

from . import sessions as hs
from .config import Settings
from .exporter import note_paths, tzinfo
from .scrub import Scrubber


def day_material(settings: Settings, day: str | None = None, cap: int = 70_000) -> str:
    tz = tzinfo(settings.timezone)
    d = dt.date.fromisoformat(day) if day else dt.datetime.now(tz).date()
    start = dt.datetime.combine(d, dt.time(), tz).timestamp()
    end = start + 86400
    if not settings.db.exists():
        return f"# Hermes activity for {d:%A %Y-%m-%d}: session database not found"
    paths = note_paths(settings)
    scrubber = Scrubber(settings.extra_scrub_patterns)
    con = hs.connect(settings.db)
    try:
        sess = [s for s in hs.list_sessions(con, start, exclude_sources=settings.exclude_sources)
                if s["started_at"] < end]
        chat = [s for s in sess if s["source"] != "kanban"]
        kan = [s for s in sess if s["source"] == "kanban"]
        out = [f"# Hermes activity for {d:%A %Y-%m-%d}: {len(chat)} chat sessions, {len(kan)} Kanban worker sessions", ""]
        for s in chat + kan:
            turns = [t for t in hs.messages(con, s["id"], s["source"], scrubber, user_label=settings.user_label)
                     if start <= t[0] < end + 6 * 3600]
            if not turns:
                continue
            title = s.get("title") or next((t[2][:90] for t in turns if t[1] != "Hermes"), "")
            out.append(f"## [{s['source']}] {' '.join(title.split())[:120]}")
            out.append(f"note: {paths.get(s['id']) or '(not exported yet)'}")
            outcomes = [t[2] for t in turns if "[kanban_" in t[2]]
            for o in outcomes[-3:]:
                out.append("outcome: " + " ".join(o[o.find("[kanban_"):].split())[:1500])
            if s["source"] != "kanban":
                for a in [t[2] for t in turns if t[1] == settings.user_label][:3]:
                    out.append("asked: " + " ".join(a.split())[:300])
            last = next((t[2] for t in reversed(turns) if t[1] == "Hermes"), "")
            if last and not outcomes:
                out.append("final reply: " + " ".join(last.split())[:900])
            out.append("")
    finally:
        con.close()
    text = "\n".join(out)
    if len(text) > cap:
        text = text[:cap] + f"\n…[truncated at {cap} chars; use vault_search / read_file for more]"
    return text
