"""Export finished Hermes sessions to the vault, one Markdown note each, then refresh the index.

Note path: <vault>/<sessions_folder>/YYYY/MM/YYYY-MM-DD-<title-slug>-<last 8 of session id>.md
A session that continues after export is rewritten in place (state keyed by session id + last activity).
No LLM. Read-only on the session database.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from pathlib import Path

from . import sessions as hs
from .config import Settings
from .index import VaultIndex
from .scrub import Scrubber

KANBAN_TITLE = re.compile(r"#\s*Kanban task (t_[0-9a-zA-Z]+):\s*(.+)")
_lock = threading.Lock()


def tzinfo(name: str):
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return dt.datetime.now().astimezone().tzinfo


def slug(s: str, n: int = 60) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-").lower()
    return s[:n].rstrip("-") or "session"


def render(sess: dict, turns: list, settings: Settings) -> tuple[Path, str]:
    tz = tzinfo(settings.timezone)
    start = dt.datetime.fromtimestamp(sess["started_at"], tz)
    title = sess.get("title") or ""
    task = ""
    if sess["source"] == "kanban" and turns:
        m = KANBAN_TITLE.search(turns[0][2])
        if m:
            task = m.group(1)
            title = title or f"{task}: {m.group(2).strip()}"
    if not title:
        first = next((t[2] for t in turns if t[1] == settings.user_label), turns[0][2])
        title = first[:80]
    title = re.sub(r"\s+", " ", title).strip()
    fm = ["---", f"date: {start:%Y-%m-%d}", f'time: "{start:%H:%M}"', f"source: {sess['source']}",
          f"session_id: {sess['id']}", f"title: {json.dumps(title, ensure_ascii=False)}"]
    if task:
        fm.append(f"kanban_task: {task}")
    fm += [f"messages: {len(turns)}", "tags: [hermes/session]", "---", "", f"# {title}", ""]
    body = []
    for ts, who, text in turns:
        t = dt.datetime.fromtimestamp(ts, tz)
        stamp = f"{t:%H:%M}" if t.date() == start.date() else f"{t:%Y-%m-%d %H:%M}"
        body.append(f"**{who}** · {stamp}\n\n{text}\n")
    rel = Path(settings.sessions_folder) / f"{start:%Y}" / f"{start:%m}" / \
        f"{start:%Y-%m-%d}-{slug(title)}-{sess['id'][-8:]}.md"
    return settings.vault / rel, "\n".join(fm + body)


def export(settings: Settings, days: float | None = None, now: float | None = None) -> dict:
    """Incremental export of sessions active in the last `days` (default: settings.export_window_days)."""
    with _lock:
        return _export(settings, settings.export_window_days if days is None else days, now)


def _export(settings: Settings, days: float, now: float | None) -> dict:
    t0 = time.time()
    now = time.time() if now is None else now
    state_p = settings.export_state
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    scrubber = Scrubber(settings.extra_scrub_patterns)
    wrote = 0
    if settings.db.exists():
        con = hs.connect(settings.db)
        try:
            for s in hs.list_sessions(con, now - days * 86400, exclude_sources=settings.exclude_sources,
                                      quiet_secs=settings.quiet_minutes * 60, now=now):
                prev = state.get(s["id"])
                if prev and prev["last"] >= s["last"]:
                    continue
                turns = hs.messages(con, s["id"], s["source"], scrubber, user_label=settings.user_label)
                if not turns:
                    state[s["id"]] = {"last": s["last"], "path": None}
                    continue
                path, text = render(s, turns, settings)
                path.parent.mkdir(parents=True, exist_ok=True)
                if prev and prev.get("path") and prev["path"] != str(path):
                    old = Path(prev["path"])
                    if old.exists() and _inside(old, settings.vault):
                        old.unlink()  # title changed: move the note
                tmp = path.with_suffix(".md.tmp")
                tmp.write_text(text, encoding="utf-8")
                tmp.replace(path)
                state[s["id"]] = {"last": s["last"], "path": str(path)}
                wrote += 1
        finally:
            con.close()
    state_p.parent.mkdir(parents=True, exist_ok=True)
    state_p.write_text(json.dumps(state))
    idx = VaultIndex(settings.vault, settings.index_db, settings.exclude_globs).update()
    return {"wrote": wrote, "index": idx, "secs": round(time.time() - t0, 3)}


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def note_paths(settings: Settings) -> dict:
    """session id -> exported note path (from the export state)."""
    p = settings.export_state
    if not p.exists():
        return {}
    return {k: v.get("path") for k, v in json.loads(p.read_text()).items()}
