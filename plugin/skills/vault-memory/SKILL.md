---
name: vault-memory
description: Use for questions about past work. Search the vault first.
version: 0.1.0
---
# Vault memory

The memory vault holds one raw Markdown note per finished Hermes chat or Kanban session
(`Sessions/YYYY/MM/`, written by the vault-memory plugin), plus any digests (`Daily/YYYY-MM-DD.md`) and notes
the user keeps there. If it is an Obsidian vault, the user reads and edits the same files.

## Rules
1. For any question about past work (what was decided, done or left open; when something happened; which
   PR, SHA, task id, path, version or error), call `vault_search` before answering from memory. Injected
   memory-provider context is a summary and can be stale or vague; exact identifiers live in the raw
   session notes.
2. Query with specific keywords (names, ids, error strings, product names), not a full sentence. When the
   first search misses, run 2-3 more with different keywords. Narrow with `since: YYYY-MM-DD` or `kind`
   (the session source, such as `kanban`, or a top-level folder such as `Daily`).
3. When the excerpt is not enough, open the note with `read_file`. Cite the note path in the answer.
4. When notes disagree, the newest one wins; say that the value changed.
5. If nothing matches, say so plainly. Do not fill gaps with guesses.
6. Never write to the session notes folder: the exporter regenerates it. Digests and the user's own notes
   may be edited when the user asks.

## Pieces
- Tools: `vault_search` (search), `vault_activity` (one day's sessions and outcomes, for digests).
- CLI: `hermes vault-memory paths | export [--days N] | index | search <keywords> | activity [YYYY-MM-DD]`.
- Blueprints: `vault-memory:nightly-digest` and `vault-memory:morning-brief` (`/blueprint`).
