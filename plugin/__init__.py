"""vault-memory: Hermes plugin that keeps a plain-Markdown memory vault of your sessions.

- Exports each finished chat and Kanban session to `<vault>/Sessions/YYYY/MM/*.md` (scrubbed, no LLM).
- `vault_search` tool: SQLite FTS5/BM25 full-text search over that vault only.
- `vault_activity` tool: one day's sessions and outcomes, the input for the nightly digest blueprint.
- Skill `vault-memory:vault-memory`, automation blueprints for a nightly digest and a morning brief, and
  a `hermes vault-memory ...` CLI.

Not a memory provider: it runs next to Honcho, Mem0 or any other provider (or none).
"""
from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

if __package__:  # loaded by Hermes as a plugin package
    from .vault_memory import config as _config
    from .vault_memory.activity import day_material
    from .vault_memory.cli import make_handler, setup
    from .vault_memory.exporter import export
    from .vault_memory.index import VaultIndex
else:  # imported as a plain module (plugin/ on sys.path, e.g. under pytest)
    from vault_memory import config as _config
    from vault_memory.activity import day_material
    from vault_memory.cli import make_handler, setup
    from vault_memory.exporter import export
    from vault_memory.index import VaultIndex

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
_state: dict[str, Any] = {"get": None}
# Throttle state per profile, keyed by the resolved cache folder: one gateway process can serve several Hermes
# profiles, and one profile's refresh or running export must not hold back another's.
_last_index: dict[str, float] = {}
_last_export: dict[str, float] = {}
_exporting: set[str] = set()
_lock = threading.Lock()

SEARCH_SCHEMA: dict[str, Any] = {
    "name": "vault_search",
    "description": (
        "Full-text (BM25) search over the user's memory vault: one Markdown note per past Hermes chat and "
        "Kanban session, plus any digests or notes kept there. Use it for questions about past work: what was "
        "decided, done or left open; exact PR numbers, commit SHAs, task ids, paths, dates, error text. Query "
        "with specific keywords (names, ids, error strings), not a whole sentence. Returns the best-matching "
        "excerpt of each note and its path; open the note with read_file for full detail. Local only; no LLM."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Keywords to match (OR-combined, stemmed; stop words dropped)."},
            "limit": {"type": "integer", "description": "Max notes to return (1-20, default 6)."},
            "kind": {"type": "string", "description": "Optional filter on the note's source (e.g. kanban, cli, telegram) or top folder."},
            "since": {"type": "string", "description": "Optional YYYY-MM-DD; only notes dated on/after this."},
            "excerpt_chars": {"type": "integer", "description": "Excerpt length per note (default 2500, max 6000)."},
        },
        "required": ["query"],
    },
}

ACTIVITY_SCHEMA: dict[str, Any] = {
    "name": "vault_activity",
    "description": (
        "List one day's Hermes chat and Kanban sessions with their outcomes and vault note paths. Input for "
        "writing a daily digest. Read-only; no LLM."
    ),
    "parameters": {
        "type": "object",
        "properties": {"day": {"type": "string", "description": "YYYY-MM-DD; default today (configured timezone)."}},
    },
}

DIGEST_PROMPT = (
    "Write the user's nightly work digest into their memory vault. Call vault_activity (no arguments) to get "
    "today's sessions. Write ONE file: {folder}/<that date, YYYY-MM-DD>.md inside the vault (vault_activity's "
    "note paths show where the vault is; create the folder if missing, overwrite the file if it exists). With "
    "0 sessions, write a two-line note saying there was no Hermes activity.\n\n"
    "Format: front matter (date, type: daily-digest, tags: [hermes/daily]), then '# <Weekday, Month D>' and "
    "four sections in short plain bullets that keep exact identifiers (PR numbers, SHAs, task ids, versions): "
    "## Done (grouped by project; each bullet links its session note as an Obsidian wikilink "
    "[[<note path relative to the vault, without .md>|session]]), ## Decided, ## Still open (what each item "
    "waits on), ## Tomorrow (at most 3 next actions). Never edit session notes. Leave out secrets and other "
    "people's personal data. Final response: one line with the path written and the bullet counts."
)
BRIEF_PROMPT = (
    "Morning brief. Read yesterday's digest note {folder}/<yesterday, YYYY-MM-DD>.md in the user's memory vault "
    "with read_file (use vault_search 'daily-digest' to find the vault folder if needed). If it is missing, "
    "reply 'no digest' and stop. Otherwise reply with a title 'Yesterday: <N> done, <M> open' and at most 3 "
    "short lines: the most important thing done, the top open item and what it waits on, and one suggested "
    "first action. No secrets."
)


def _settings():
    """Settings with absolute paths, resolved against the Hermes home active in the calling thread."""
    return _config.load(_state["get"])


def _index(st) -> VaultIndex:
    return VaultIndex(st.vault, st.index_db, st.exclude_globs)


def _args(args: Any) -> dict:
    if isinstance(args, str):
        try:
            return json.loads(args) or {}
        except ValueError:
            return {"query": args}
    return dict(args or {})


def handle_search(args: Any, **_: Any) -> str:
    a = _args(args)
    q = str(a.get("query") or "").strip()
    if not q:
        return json.dumps({"error": "query is required"})
    limit = max(1, min(int(a.get("limit") or 6), 20))
    chars = max(300, min(int(a.get("excerpt_chars") or 2500), 6000))
    try:
        st = _settings()
        idx = _index(st)
        key = str(st.cache)
        with _lock:
            if time.time() - _last_index.get(key, 0.0) > st.index_refresh_seconds:
                idx.update()
                _last_index[key] = time.time()
        hits = idx.search(q, k=limit, chars=chars, kind=a.get("kind") or None, since=a.get("since") or None)
        return idx.format(q, hits)
    except Exception as e:  # noqa: BLE001 - a tool must answer, not raise
        log.warning("vault_search failed: %s", e)
        return json.dumps({"error": f"vault_search failed: {e}"})


def handle_activity(args: Any, **_: Any) -> str:
    a = _args(args)
    try:
        return day_material(_settings(), a.get("day") or None)
    except Exception as e:  # noqa: BLE001
        log.warning("vault_activity failed: %s", e)
        return json.dumps({"error": f"vault_activity failed: {e}"})


def _export_in_background(force: bool = False) -> None:
    # Resolve config and every path here, in the hook's thread, where the calling profile's Hermes home is bound.
    st = _settings()
    if not st.auto_export:
        return
    key = str(st.cache)
    with _lock:
        due = force or time.time() - _last_export.get(key, 0.0) > st.auto_export_interval_minutes * 60
        if not due or key in _exporting:
            return
        _exporting.add(key)
        _last_export[key] = time.time()

    def run():
        try:
            export(st)
        except Exception as e:  # noqa: BLE001 - never break a turn
            log.warning("vault-memory export failed: %s", e)
        finally:
            with _lock:
                _exporting.discard(key)

    # Run in a copy of the caller's context as well, so anything the export reads from context variables
    # (Hermes binds the active profile there) matches the profile whose hook fired.
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(run,), name="vault-memory-export", daemon=True).start()


def on_session_end(**_: Any) -> None:  # fires after every turn; throttled
    _export_in_background()


def on_session_finalize(**_: Any) -> None:
    _export_in_background(force=True)


def register(ctx: Any) -> None:
    _state["get"] = getattr(ctx, "get_config", None)
    ctx.register_tool(name="vault_search", toolset="vault_memory", schema=SEARCH_SCHEMA, handler=handle_search,
                      description=SEARCH_SCHEMA["description"], emoji="🗂️")
    ctx.register_tool(name="vault_activity", toolset="vault_memory", schema=ACTIVITY_SCHEMA,
                      handler=handle_activity, description=ACTIVITY_SCHEMA["description"], emoji="📅")
    if hasattr(ctx, "register_skill"):
        ctx.register_skill("vault-memory", HERE / "skills" / "vault-memory" / "SKILL.md",
                           description="Use for questions about past work. Search the vault first.")
    if hasattr(ctx, "register_hook"):
        ctx.register_hook("on_session_end", on_session_end)
        ctx.register_hook("on_session_finalize", on_session_finalize)
    if hasattr(ctx, "register_cli_command"):
        ctx.register_cli_command("vault-memory", "Export, index and search the memory vault", setup,
                                 make_handler(_state["get"]))
    if hasattr(ctx, "register_automation_blueprint"):
        ctx.register_automation_blueprint(
            "nightly-digest", title="Vault nightly digest",
            description="Each night, write a Daily/<date>.md digest of the day's Hermes work into the vault.",
            schedule_template="{minute} {hour} * * *", prompt_template=DIGEST_PROMPT,
            slots=[{"name": "time", "type": "time", "label": "What time?", "default": "23:30"},
                   {"name": "folder", "type": "text", "label": "Digest folder in the vault", "default": "Daily"}],
            deliver_default="local", category="daily", skills=["vault-memory:vault-memory"], tags=["memory", "daily"])
        ctx.register_automation_blueprint(
            "morning-brief", title="Morning brief from the vault digest",
            description="Each morning, a three-line summary of yesterday's digest.",
            schedule_template="{minute} {hour} * * *", prompt_template=BRIEF_PROMPT,
            slots=[{"name": "time", "type": "time", "label": "What time?", "default": "07:00"},
                   {"name": "folder", "type": "text", "label": "Digest folder in the vault", "default": "Daily"},
                   {"name": "deliver", "type": "enum", "label": "Where to deliver?", "default": "origin",
                    "options": ["origin", "local", "telegram", "discord", "email"], "strict": False}],
            deliver_default="origin", category="daily", skills=["vault-memory:vault-memory"], tags=["memory", "daily"])
