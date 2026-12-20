"""SQLite FTS5 / BM25 full-text index over one Markdown vault.

- `VaultIndex(vault, db).update()` re-indexes only notes whose mtime or size changed and drops deleted ones.
- `.search(query)` returns the top notes (title weighted x4 over body) with the best-matching excerpt of each.

Only files inside the configured vault are read: symlinks that resolve outside it are skipped, and dot
folders (.obsidian, .trash, .git) are ignored. Pure stdlib; no LLM, no network.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from collections.abc import Iterable
from fnmatch import fnmatch
from pathlib import Path

SKIP_DIRS = {".obsidian", ".trash", ".git"}
STOP = frozenset(
    """a an and are as at be been but by can could did do does for from had has have how i if in into is it its
of on or our over should so than that the their them then there these they this to under up was we were what
when where which who whom why will with would you your about after before give gave get got use used using via
done any all also exactly""".split()
)
# Unicode-aware, matching the index's unicode61 tokenizer.
TOKEN_RE = re.compile(r"[^\W_][\w.#-]*")


def keywords(query: str, stop: Iterable[str] = STOP) -> list[str]:
    """Distinct keywords of a query, in order, without stop words or 1-char tokens."""
    stop = {s.lower() for s in stop}
    seen: set[str] = set()
    out: list[str] = []
    for t in TOKEN_RE.findall(query or ""):
        t = t.strip(".-#")
        if len(t) < 2 or t.lower() in stop or t.lower() in seen:
            continue
        seen.add(t.lower())
        out.append(t)
    return out


def fts_query(query: str, stop: Iterable[str] = STOP) -> str:
    """FTS5 MATCH expression: quoted keywords OR-combined (quoting makes punctuation safe)."""
    return " OR ".join('"' + t.replace('"', "") + '"' for t in keywords(query, stop))


def best_window(body: str, query: str, size: int, stop: Iterable[str] = STOP) -> str:
    """The `size`-char window of `body` containing the most keyword occurrences."""
    if len(body) <= size:
        return body
    terms = [t.lower() for t in keywords(query, stop)]
    low, step = body.lower(), max(1, size // 4)
    best, best_score = 0, -1
    for start in range(0, max(1, len(body) - size + step), step):
        score = sum(low[start:start + size].count(t) for t in terms)
        if score > best_score:
            best, best_score = start, score
    return ("…" if best else "") + body[best:best + size] + ("…" if best + size < len(body) else "")


def parse_note(text: str, fallback_title: str) -> tuple[dict, str]:
    """Split simple YAML front matter (key: value lines) from the body."""
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end > 0:
            for line in text[4:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"')
            body = text[end + 4:].lstrip("-").lstrip("\n")
    meta.setdefault("title", fallback_title)
    return meta, body


class VaultIndex:
    def __init__(self, vault: str | os.PathLike, db: str | os.PathLike, exclude_globs: Iterable[str] = (),
                 stop: Iterable[str] = STOP):
        self.stop = frozenset(s.lower() for s in stop)
        self.vault = Path(vault).expanduser()
        self.db = Path(db).expanduser()
        self.exclude_globs = tuple(exclude_globs)

    # -- storage -------------------------------------------------------------------------------------
    def _con(self) -> sqlite3.Connection:
        self.db.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.db, timeout=30)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INTEGER)")
        c.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5(title, body, path UNINDEXED, date UNINDEXED, "
            "kind UNINDEXED, tokenize='porter unicode61')"
        )
        return c

    def _inside(self, p: Path) -> bool:
        try:
            p.resolve().relative_to(self.vault.resolve())
            return True
        except ValueError:
            return False

    def iter_notes(self):
        """Yield (absolute path, vault-relative posix path) for every indexable note."""
        if not self.vault.is_dir():
            return
        for root, dirs, files in os.walk(self.vault):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            for f in sorted(files):
                if not f.endswith(".md"):
                    continue
                p = Path(root) / f
                rel = p.relative_to(self.vault).as_posix()
                if any(fnmatch(rel, g) for g in self.exclude_globs):
                    continue
                if not self._inside(p):  # symlink pointing outside the vault
                    continue
                yield p, rel

    # -- public API ----------------------------------------------------------------------------------
    def update(self) -> dict:
        t0 = time.time()
        c = self._con()
        known = {r[0]: (r[1], r[2]) for r in c.execute("SELECT path, mtime, size FROM files")}
        seen: set[str] = set()
        added = changed = 0
        for p, rel in self.iter_notes():
            seen.add(rel)
            st = p.stat()
            if known.get(rel) == (st.st_mtime, st.st_size):
                continue
            try:
                meta, body = parse_note(p.read_text(errors="replace"), p.stem)
            except OSError:
                continue
            if rel in known:
                c.execute("DELETE FROM notes WHERE path=?", (rel,))
                changed += 1
            else:
                added += 1
            kind = meta.get("source") or meta.get("kind") or rel.split("/", 1)[0]
            c.execute(
                "INSERT INTO notes(title, body, path, date, kind) VALUES (?,?,?,?,?)",
                (meta["title"], body, rel, meta.get("date", ""), kind),
            )
            c.execute("INSERT OR REPLACE INTO files VALUES (?,?,?)", (rel, st.st_mtime, st.st_size))
        gone = [r for r in known if r not in seen]
        for rel in gone:
            c.execute("DELETE FROM notes WHERE path=?", (rel,))
            c.execute("DELETE FROM files WHERE path=?", (rel,))
        c.commit()
        n = c.execute("SELECT count(*) FROM files").fetchone()[0]
        c.close()
        return {"notes": n, "added": added, "changed": changed, "removed": len(gone), "secs": round(time.time() - t0, 3)}

    def search(self, query: str, k: int = 8, chars: int = 3000, kind: str | None = None, since: str | None = None):
        fq = fts_query(query, self.stop)
        if not fq:
            return []
        c = self._con()
        sql = "SELECT title, path, date, kind, body, bm25(notes, 4.0, 1.0) AS s FROM notes WHERE notes MATCH ?"
        args: list = [fq]
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        if since:
            sql += " AND date >= ?"
            args.append(since)
        sql += " ORDER BY s LIMIT ?"
        args.append(int(k))
        rows = c.execute(sql, args).fetchall()
        c.close()
        return [
            {"title": t, "path": p, "date": d, "kind": kd, "score": round(s, 3), "excerpt": best_window(b, query, chars, self.stop)}
            for t, p, d, kd, b, s in rows
        ]

    def format(self, query: str, hits: list[dict]) -> str:
        if not hits:
            return f"No vault notes matched: {query!r}"
        return "\n\n".join(
            f"### [{i}] {h['title']}\nnote: {self.vault / h['path']} | date: {h['date']} | kind: {h['kind']}\n\n{h['excerpt']}"
            for i, h in enumerate(hits, 1)
        )
