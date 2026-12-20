# Nightly vault digest (cron prompt template)

Schedule suggestion: `30 23 * * *` (local time). Skills: `vault-memory`. Deliver to wherever you read summaries.

---

Write today's digest note for my Markdown vault.

1. Call `vault_activity` with no date (today). It returns today's exported session notes with their outcome
   lines (Kanban completions/blocks, last replies) and today's note paths.
2. Write ONE note at `<vault>/Daily/YYYY-MM-DD.md` (`hermes vault-memory paths` prints the vault root; create
   the folder if missing) with:
   - `## Decisions` — what I decided or approved, with the exact identifiers (PR numbers, SHAs, IDs, versions).
   - `## Shipped / changed` — what merged, deployed or changed state, newest value only, with identifiers.
   - `## Open` — blocked or waiting items and who they wait on.
   - `## Sessions` — a `[[wikilink]]` to every session note you used.
3. Copy identifiers verbatim from the session notes; never paraphrase or round them. If a fact is unclear,
   link the session instead of guessing.
4. The digest is an index, not a replacement: the full session notes stay in the vault and remain searchable.
5. Reply with the note path and a 3-line summary. If there was no activity, write nothing and say so.
