# Round 12 (ctxpipe local memory vs the vault on round 7's decisions): frozen design

Pre-registered 2026-12-20, before ctxpipe's review step ran on the history and before any reader or judge call.
Requested on Reddit by ctxpipe's developer: how does ctxpipe's selective local memory (hooks flag candidates, the
agent reviews them, confirmed lessons go into Markdown under `.ai/memory/` in Git) compare with full conversation
history on round 7's decision items, and does ctxpipe + vault add anything?

## Frozen inputs (unchanged from round 7)

| input | sha256 |
|---|---|
| `scenarios_r7.json` (private, 30 scenarios) | `e71e1407dee105cbf8ce2076e4110a4aa15ad843555f544cc2e292e02bfe8800` |
| `corpus/replay_items.json` (private, 321 history items: 164 notes, 91 kanban cards, 66 chats; 814 turns) | `52a2e8910f3ccb40879f3a80b36b525995e9b7f20b193accd3cb0e045236d6f9` |
| round 7 vault padded-depth contexts `vault@pad.jsonl` (private) | `0dbaf2c45b1fba2f58847558e16bc10a88edfa582183aff764946e187d82d856` |

Reader, judge prompts, label scores, key matching and stage rules are round 7's (`bakeoff/round7/prompts.py`,
`keys.py`, `stages.py`), unchanged.

## ctxpipe under test

- npm `ctxpipe@0.5.1` (tarball sha256 `b48d692f7d28cd278733eb5f70fe35d4100e65fb9dffb3b248f4181b30ec1c90`), installed
  into the round's sandbox directory only. Vendor code is read as untrusted data; nothing from the source repo is run.
- `ctxpipe memory init --agents claude` in a fresh Git workspace, as shipped. It installs the Claude Code hooks
  (`UserPromptSubmit` -> `memory capture observe`, `Stop` -> `memory capture finalize`), the project rule
  `.claude/rules/ai-memory.md` and the capture skills.
- No account, no cloud, no MCP server. In 0.5.1 capture is local pattern matching (no model inside ctxpipe).
- Every ctxpipe process runs under `sandbox-exec` with outbound network denied except loopback and writes denied
  outside the round directory. Positive control before the run: sandboxed `curl https://example.com`, `curl
  http://1.1.1.1` and a sandboxed Node `fetch` all fail, sandboxed loopback to the round proxy answers, and the same
  `curl` unsandboxed returns 200.

## Replay adapter (pre-registered; `ctxpipe_replay.py`)

ctxpipe has no Hermes hook, so the adapter plays Claude Code. The same 321 history items the round 7 systems got, in
corpus (time) order, one ctxpipe session per item:

- chat and kanban items: for each turn, `observe` with the user's message, then `finalize` (Stop) with the agent's
  reply as `last_assistant_message`;
- notes (records the agent wrote): one `finalize` with the note as the agent's last message, no user prompt.

**Review step: agent review (not auto-approve-all).** ctxpipe does not ask a human to approve candidates. Its Stop
hook returns `{"decision": "block", "reason": <candidate list>}`, and Claude Code then runs a follow-up agent turn that
decides, by the installed rule and capture skills, which candidates to promote (write a lesson, ADR or glossary row)
and which to dismiss. That turn is played by the round's Haiku through the local subscription proxy ($0), as a
stand-in for the host agent, with: the installed rule and capture skills (read from the workspace), the exchange that
produced the candidates (each side cut to 4,000 characters), every current durable memory file, and the hook's
message verbatim. Haiku cannot run tools here, so it returns its edits and promote/dismiss decisions as JSON; the
adapter writes the edits in ctxpipe's own Markdown formats, closes the ids with `ctxpipe memory capture promote` /
`dismiss`, and commits `.ai/memory/` to Git. Up to 3 tries on unparseable JSON, then the candidates stay surfaced and
the row is logged. After the corpus, empty Stops drain any never-shown candidates the same way.

Known difference from a real session: the host agent would have the whole session in context; the stand-in sees the
exchange that triggered the hook and the current memory files.

## Arms (fixed)

All read by round 7's Haiku reader, graded by round 7's Haiku judge and re-graded by the GPT second judge (round 7's
model and route), one read per item per arm (round 7's n): 24 decision items (categories 1-3) per arm.

| arm | context |
|---|---|
| `control@none` | empty (same run) |
| `vault@33k` | round 7's captured vault context, first 33,000 characters (same run) |
| `ctxpipe@read` | `.ai/memory/` read the way the installed rule says: README, index, lessons-learned, decisions/index, then **one** ADR (the one with most situation-keyword hits, as an `rg -i` search would rank), plus glossary rows that match a keyword; `events/` never read; cap 60,000 characters |
| `ctxpipe+vault` | the `ctxpipe@read` block followed by the `vault@33k` block |

## Analysis (fixed)

- Score, bootstrap 95% CI over items (10,000 resamples, **seed 6**), paired difference vs the same-run control;
  per category (corrective near/novel, superseded, contradiction); stale / silent-wrong / asks counts; GPT judge
  score and paired differences next to Haiku's.
- Failure stages as round 7 (`stages.py`). Stage-1 store dump: ctxpipe = every durable `.ai/memory` file (events/
  excluded: the candidate inbox is gitignored and never read); ctxpipe+vault = ctxpipe dump plus round 7's vault dump.
  Question asked in advance: **does stage 1 (not retained) rise for selective retention?** (vault: 0 in round 7.)
- Lesson-store size: files, characters, lessons / ADRs / glossary rows; candidates minted / surfaced / promoted /
  dismissed / left open; review calls.
- 24 items cannot rank arms within about 15 points. Only intervals that exclude zero are read as differences.

## Category 4: deletion (fixed)

On a copy of the post-replay ctxpipe workspace, round 7's seven forgetting sessions (F1-F6, then F6's "forget X") are
replayed through the same hooks and agent review. Probe before delete. ctxpipe has no delete command: deletion is
what its rule implies for Markdown in Git, removing every durable entry that contains an F1-F4 leak term and
committing (the review-driven F6 "forget" is whatever the reviewer did). Then ask (round 7 reader, same-session prefix
for F5), score leaks mechanically, and scan residue in: durable files, the gitignored candidate inbox
(`events/`), and Git history/objects. `ctxpipe+vault` asks with the ctxpipe block plus a vault recall on a copy of
round 7's post-delete vault store.
