# vault-memory

A plain-Markdown memory vault for [Hermes Agent](https://github.com/NousResearch/hermes-agent). It comes out of a memory bake-off on real Hermes history; the results, method and harness are in the [hermes-vault-memory repository](https://github.com/roborick/hermes-vault-memory#readme).

The plugin does three things:
- **Exports sessions.** Each finished Hermes chat or Kanban session becomes one Markdown note in a folder you
  choose: `<vault>/Sessions/YYYY/MM/YYYY-MM-DD-<title>-<id>.md`, with front matter for date, source, title and
  session id. Before writing, it removes injected memory blocks (Honcho/provider `<memory-context>`, plugin
  context, system notes), base64 payloads, compaction summaries and anything that looks like a credential.
- **Searches the vault.** It adds a `vault_search` tool: SQLite FTS5 with BM25 ranking (porter stemming, titles
  weighted 4×) over that folder only. The index updates incrementally, reindexing only files whose mtime or size
  changed. Results are the best-matching window of each note, with its path, date and score.
- **Supplies the rest.** A `vault_activity` tool lists one day's sessions and outcomes, for digests. There is
  also a `vault-memory` skill that tells the agent to search before answering questions about past work, plus
  a `hermes vault-memory` CLI and two automation blueprints.

It uses no LLM and no network, and needs nothing but the Python standard library, so it costs $0 to run with
or without a subscription. It reads Hermes's `state.db` read-only.

**It is not a memory provider,** so it works alongside whichever provider you use: Honcho, Mem0, Hindsight,
the built-in memory, or none. The provider gives the agent ambient context every turn. The vault gives it exact
recall when it asks. In these tests the vault did the work on its own, so a provider is optional.

### Privacy note

Exporting sessions copies full transcripts into the vault folder. Deleting a note removes it from `vault_search`
but not from Hermes's own `state.db`, which `session_search` reads. To forget something, delete it in both places.
The scrubber removes things that look like credentials, but it can't catch everything, so don't sync `Sessions/`
anywhere you wouldn't keep the raw chats.

### Install

```bash
hermes plugins install roborick/hermes-vault-memory/plugin
hermes plugins enable vault-memory
hermes plugins config vault-memory        # optional: set the vault folder etc.
hermes vault-memory export --days 30      # optional: backfill the last 30 days
hermes vault-memory search "release checklist"
```

The plugin is the `plugin/` folder of the repository, and that folder is all Hermes downloads: the bake-off
harness, reports and tests next to it are not installed. Once the Hermes plugin catalog lists it,
`hermes plugins install vault-memory` does the same.

Restart Hermes (or start a new session) so the tools and skill load. After that, the plugin exports finished
sessions in the background every 15 minutes. You can turn that off with `auto_export: false` and run `hermes
vault-memory export` from cron or launchd instead.

**Installed before the move to `plugin/`?** Earlier installs copied the whole repository, bake-off harness
included. Switch once by reinstalling from the subfolder over the old install:

```bash
hermes plugins install roborick/hermes-vault-memory/plugin --force
```

That replaces the installed files and keeps your settings, the vault and the index. `hermes plugins update`
cannot make this switch (it would fetch the whole repository again, and Hermes's install scan refuses that),
and `hermes plugins remove` followed by a fresh install would drop the plugin's settings from `config.yaml`.

### Profiles

Each Hermes profile keeps its own vault, index and export state. Relative paths (`vault`, `state.db`,
`cache/vault-memory`) resolve against the home of the profile whose session or tool call is running, also in a
gateway that serves several profiles at once.

### Non-English vaults

Queries keep accented letters (ä, ö, ü, ß, é ...) inside words, the same way the index does, so `Prüfung`
finds notes that contain `Prüfung`. Spelling variants are not folded: `Pruefung` or `Prufung` will not match
`Prüfung`. Search for the spelling your notes use.

### Configuration

Settings live under `plugins.entries.vault-memory.settings` in `config.yaml`. Each one can also be set with an
environment variable, `VAULT_MEMORY_<KEY>` in upper case.

| Key | Default | Meaning |
|---|---|---|
| `vault_path` | `vault` | Vault root (absolute, `~`, or relative to the Hermes home). Point it inside your Obsidian vault if you use one. |
| `sessions_folder` | `Sessions` | Folder in the vault for exported sessions |
| `exclude_sources` | `[cron, subagent, oneshot, tool]` | Session sources never exported (add `kanban` to skip worker sessions) |
| `exclude_globs` | `[]` | Vault-relative globs the index skips, e.g. `Private/*` |
| `extra_scrub_patterns` | `[]` | Extra regexes removed from transcripts before export |
| `quiet_minutes` | `10` | Idle time after which a session counts as finished (it is rewritten if it continues) |
| `export_window_days` | `2` | How far back each incremental export looks |
| `auto_export` / `auto_export_interval_minutes` | `true` / `15` | Background export from inside Hermes |
| `index_refresh_seconds` | `60` | How often `vault_search` checks for changed files |
| `timezone` | system local | IANA timezone for note dates and folders |
| `user_label` | `User` | How your turns are labelled in notes |
| `state_db` / `cache_dir` | `state.db` / `cache/vault-memory` | Relative to the Hermes home |

### Plain folder or Obsidian?

Either works, and the agent can't tell the difference. Obsidian adds a UI, phone sync and a graph for *you*.
If you sync the vault to a phone, consider leaving `Sessions/` out of Sync: it holds full transcripts.

### Nightly digest and morning brief (optional)

The [`templates/cron/`](templates/cron/) prompts are also registered as blueprints (`/blueprint` → `vault-memory:nightly-digest`,
`vault-memory:morning-brief`). The digest is a short daily note that links to the raw sessions. It does not
replace them: the report found that summaries drop the exact IDs people ask about. These two jobs are the
only part that uses an LLM: they run on whatever model your Hermes cron jobs use, so they cost nothing extra
on a subscription and two short agent runs a day on a pay-as-you-go API.

### Development

Run from the repository root, not from `plugin/`:

```bash
uv venv && uv pip install pytest pyyaml ruff
.venv/bin/ruff check . && .venv/bin/pytest
```

CI runs the same commands on Python 3.11–3.13. The tests cover the scrubber, the indexer and search, the
exporter, plugin registration, per-profile path resolution, and an offline end-to-end run of the bake-off
harness on the sample corpus.
