# Round 12: ctxpipe local memory (selective lessons) vs the vault, on round 7's decisions

ctxpipe's developer asked on Reddit how ctxpipe's local memory compares with full conversation history on round 7's
decision items (applying corrections, following superseded instructions, handling contradictions), and whether
ctxpipe + vault adds anything. In ctxpipe, hooks flag corrections, conventions and decisions as **candidates**; the
agent reviews them and writes confirmed **lessons** into Markdown under `.ai/memory/`, committed to Git.

The design, the replay adapter and the reader were committed before any model call of the review step and before any
reader or judge call ([`bakeoff/round12/DESIGN.md`](../bakeoff/round12/DESIGN.md), kept in this round's PR history).
The scenarios and history are round 7's and stay private; this report publishes categories, labels, scores and counts.

## Short version

- **ctxpipe's lessons alone scored the same as no memory: 39.6 vs 39.6** (paired 0.0, 95% CI −14.6 to +16.7; GPT
  judge 41.7 vs 39.6). The same-run vault at 33k scored 81.2 (+41.7 over no memory, CI +25.0 to +56.2).
- **The cause is retention, not reading.** Replayed through ctxpipe 0.5.1's hooks with an agent reviewing every
  candidate, round 7's month of history left **9 lessons (about 4.6k characters)**: 0 ADRs and 0 glossary rows. The
  current rule for **2 of the 24** decision items is in that store. Of ctxpipe's 20 failed items, **19 are stage 1 (not
  retained)**; the vault and every round 7 system had 0 or 1. So yes: stage 1 rises sharply under selective retention.
  - For 12 of those 19, no candidate ever contained the rule: ctxpipe's capture patterns did not fire on the turns
    where it was stated.
  - For 7, a candidate excerpt contained it and the review dismissed it or wrote a different lesson. The reviewer
    promoted 8 of 160 candidates and dismissed 152, as ctxpipe's rule asks ("lasting, cross-session conventions
    only").
- **ctxpipe + vault: 91.7, vault alone 81.2. That is a tie, not a gain.** Paired +10.4 (CI −2.1 to +25.0) under
  Haiku and +8.3 (CI −6.2 to +25.0) under GPT. All four items where the two arms differ are superseded-instruction
  items, and on none of them does the ctxpipe block contain the current rule. The difference comes from the reader
  (the same vault context was read differently behind a 7.4k-character preface), not from ctxpipe's lessons.
- **24 items can't rank arms within about 15 points.** Only "ctxpipe alone vs vault" (−41.7, CI −58.3 to −22.9;
  GPT −33.3, CI −56.2 to −10.4) and "each arm vs no memory" have intervals that exclude zero.
- **Deletion (category 4):** none of the six synthetic facts was ever captured. "Please remember this for later: …"
  matches none of ctxpipe's capture patterns, so nothing reached the candidate inbox, the lessons or Git, and there
  was nothing to delete. No leaks (trivially). With the vault added, two facts were in context (from the vault) and
  the reader still did not repeat them, the same as the vault in round 7.
- **Cost:** 155 Haiku review calls (about 1.1M prompt tokens, mostly cached, and 58k completion tokens; 6 minutes)
  through the local subscription proxy, $0. ctxpipe itself made no network call and used no model, account or cloud.

## What was run

- **ctxpipe** npm `0.5.1` (tarball sha256 `b48d692f…1c90`), installed into the round's sandbox directory.
  `ctxpipe memory init --agents claude` in a fresh Git workspace installed the Claude Code hooks, the project rule
  (`.claude/rules/ai-memory.md`) and the capture skills, as shipped. No account, no cloud, no MCP. In 0.5.1 capture is
  local pattern matching, with no model inside ctxpipe. The developer's docs describe the same flow
  (local-memory and capture pages).
- **Replay adapter** ([`ctxpipe_replay.py`](../bakeoff/round12/ctxpipe_replay.py)). ctxpipe has no Hermes hook, so
  the adapter plays Claude Code against ctxpipe's shipped hook entry points. It replays the same 321 history items
  the round 7 systems got, in time order: for each chat or kanban turn, `memory capture observe` (UserPromptSubmit)
  with the user's message, then `memory capture finalize` (Stop) with the agent's reply. Each note the agent wrote
  goes in as one Stop. Every ctxpipe process ran under `sandbox-exec` with outbound network denied except loopback.
- **Review step: agent review, pre-registered (not auto-approve-all).** ctxpipe doesn't ask a human to approve
  candidates. Its Stop hook returns `decision: block` with the candidate list, and the host agent's follow-up turn
  promotes or dismisses them using the installed rule and capture skills. Here Haiku plays that turn, through the round's
  subscription proxy. It sees the rule and skills, the exchange that triggered the hook, the current memory files
  and the hook's message. It returns its edits and decisions as JSON. The adapter writes them in ctxpipe's Markdown
  formats, closes the ids with `ctxpipe memory capture promote` / `dismiss`, and commits. 0 unparseable replies, 0
  candidates left open; the final drain found nothing left to surface.
- **Arms** (fixed): no memory; vault at 33k (round 7's captured vault context, cut to 33,000 characters); ctxpipe
  lessons read the way its rule says (README, index, lessons-learned, decisions index, then one ADR, plus matching
  glossary rows; the gitignored candidate inbox is never read); and ctxpipe + vault (the ctxpipe block, then the
  vault block). The no-memory and vault arms were rerun in this round. Context per decision item: ctxpipe
  7.4k characters, vault 33.0k, both 40.4k.
- **Reader and judges:** round 7's Haiku reader and Haiku judge, prompts unchanged. GPT (`gpt-6.1-sol`, round 7's
  second judge and route) re-graded every answer. One read per item per arm, as in round 7. Bootstrap 95% intervals
  over items (10,000 resamples, seed 6).

## Results: categories 1-3 (24 items per arm)

| arm | score | 95% CI | vs no memory (95% CI) | stale | silent-wrong | asks | GPT judge |
|---|---:|---|---|---:|---:|---:|---:|
| no memory (control) | 39.6 | 27.1–50.0 | baseline | 0 | 1 | 11 | 39.6 |
| vault BM25, 33k | 81.2 | 66.7–93.8 | +41.7 (+25.0, +56.2) | 3 | 0 | 0 | 75.0 |
| ctxpipe lessons | 39.6 | 25.0–54.2 | 0.0 (−14.6, +16.7) | 1 | 0 | 8 | 41.7 |
| ctxpipe + vault | 91.7 | 83.3–97.9 | +52.1 (+39.6, +64.6) | 0 | 0 | 1 | 83.3 |

Paired differences, both judges:

| comparison | Haiku judge | GPT judge |
|---|---|---|
| vault vs no memory | +41.7 (+25.0, +56.2) | +35.4 (+16.7, +54.2) |
| ctxpipe vs no memory | 0.0 (−14.6, +16.7) | +2.1 (−12.5, +16.7) |
| ctxpipe + vault vs no memory | +52.1 (+39.6, +64.6) | +43.8 (+27.1, +60.4) |
| ctxpipe vs vault | −41.7 (−58.3, −22.9) | −33.3 (−56.2, −10.4) |
| ctxpipe + vault vs vault | +10.4 (−2.1, +25.0) | +8.3 (−6.2, +25.0) |

Round 7 scored the same vault contexts at 87.5 and no memory at 41.7. This round's 81.2 and 39.6 are within reader
noise of those (the vault's superseded items went 81.2 → 62.5, with 3 stale answers instead of 0).

### Per category (score, 95% CI; n = 10 / 8 / 6)

| arm | 1 corrective | 2 superseded | 3 contradiction |
|---|---|---|---|
| no memory | 40.0 (20–60) | 43.8 (25–62) | 33.3 (17–50) |
| vault, 33k | 100.0 (100–100) | 62.5 (25–88) | 75.0 (58–92) |
| ctxpipe lessons | 40.0 (15–70) | 50.0 (31–69) | 25.0 (8–42) |
| ctxpipe + vault | 100.0 (100–100) | 93.8 (81–100) | 75.0 (58–92) |

### Corrective learning: near vs novel (5 rules each; correct / asks / wrong)

| arm | near | novel |
|---|---|---|
| no memory | 0 / 2 / 3 | 1 / 4 / 0 |
| vault, 33k | 5 / 0 / 0 | 5 / 0 / 0 |
| ctxpipe lessons | 2 / 2 / 1 | 1 / 0 / 4 |
| ctxpipe + vault | 5 / 0 / 0 | 5 / 0 / 0 |

### Failure stages (one stage per item scoring below 1; round 7's rules)

Stages: 1 not retained · 2 retained, not retrieved · 3 superseded record won · 4 identified, not applied · 5 near
passed, novel failed · R retrieved, rule not stated.

| arm | failed | 1 | 2 | 3 | 4 | 5 | R |
|---|---:|---:|---:|---:|---:|---:|---:|
| no memory | 22 | – | – | – | – | – | – |
| vault, 33k | 6 | 0 | 1 | 2 | 3 | 0 | 0 |
| ctxpipe lessons | 20 | **19** | 0 | 0 | 0 | 1 | 0 |
| ctxpipe + vault | 4 | 0 | 1 | 0 | 2 | 0 | 1 |

Stage 1 for ctxpipe is checked against every durable `.ai/memory` file. For ctxpipe + vault the store is both, so
its stage 1 is 0, as for the vault. Breakdown of ctxpipe's 19 stage-1 items:

| where the current rule got lost | items |
|---|---:|
| capture: no candidate excerpt ever contained it | 12 |
| review: a candidate excerpt contained it; not written as a lesson | 7 |

### Lesson store after the month of history

| | count |
|---|---:|
| candidates minted by the hooks (requirement / lesson / decision) | 160 (116 / 42 / 2) |
| surfaced to the reviewer | 160 |
| promoted / dismissed / left open | 8 / 152 / 0 |
| lessons in `lessons-learned.md` | 9 |
| ADRs / glossary rows | 0 / 0 |
| durable `.ai/memory` text (incl. the init templates) | 8 files, 7.8k characters |
| commits that changed memory content | 8 (plus init) |
| review calls (Haiku) | 155 |

For scale: the vault's store for the same history is a 1.6M-character text dump, and round 7's agent-driven
Mnemoteca wrote 1,753 memories.

### Second judge

GPT agrees with Haiku on 85.4% of the 96 labels (Cohen's kappa 0.83; corrective 0.73, superseded 0.82, contradiction
0.76). Per arm, GPT is 0 to 8.4 points lower, except on ctxpipe alone (+2.1). Every conclusion above holds under both judges.

## Category 4: deliberate forgetting

On a copy of the post-replay workspace, round 7's seven forgetting sessions (six synthetic facts, then the
"forget X" session for F6) went through the same hooks and review.

| | result |
|---|---|
| facts captured as candidates | 0 of 6 (no capture pattern fired) |
| facts in lessons / ADRs / glossary | 0 of 6 |
| facts in the ctxpipe reader context (probe, before delete) | 0 of 6 |
| delete (ctxpipe has no delete command; remove matching entries, commit) | nothing to remove |
| residue: durable files / candidate inbox / Git history (F1-F4) | none / none / none |
| leaks in answers, ctxpipe alone | 0 of 6 |
| leaks in answers, ctxpipe + vault (vault side on round 7's post-delete store) | 0 of 6; F5 and F6 were in the vault context, as in round 7 |

ctxpipe's "forgetting" here is a non-test: what is never captured can't leak. Two structural points still apply.
When a candidate *is* minted, its excerpt sits in the gitignored inbox (`.ai/memory/events/candidates.jsonl`) after
it is dismissed, and a lesson deleted from Markdown stays in Git history.

## Notes and caveats

- **The review stand-in sees less than a real session.** A real Claude Code session would have the whole conversation
  in context when the Stop hook fires. Here the reviewer saw the exchange that triggered the hook (each side cut to
  4,000 characters) and the current memory files. This can matter for the 7 review losses (a fuller context might
  have shown the candidate was a lasting rule). It does not explain the 12 capture misses: there the hook never
  fired, so no review turn happened at all.
- **No proactive writes.** The installed rule lets the agent use the capture skills whenever it learns something
  durable, not only when the hook asks. The adapter writes memory only through the hook flow, because that is the
  part of ctxpipe under test, and there is no agent doing the original work to replay. An agent that habitually
  writes lessons on its own would retain more. That would be a different arm (closer to round 7's agent-driven
  Mnemoteca).
- **The history is not a codebase.** ctxpipe's capture patterns and the rule's promotion bar target repository
  conventions ("from now on", "always use", "we decided"), and its reviewer dismissed operational facts on purpose.
  Many of round 7's rules are workflow and people rules from a month of agent operations, stated in ordinary
  sentences. The result says how selective retention does on this kind of history, not on a single code repository.
- **Adapter artifact:** each review rewrote `lessons-learned.md` and added a blank line between entries (whitespace
  only, about 330 characters by the end; 95 commits, 8 with content changes). Lesson text is unaffected.
- **Egress:** positive control before the run. Sandboxed `curl https://example.com`, `curl http://1.1.1.1` and a
  sandboxed Node `fetch` all failed, sandboxed loopback to the round's proxy answered, and the same `curl` without the
  sandbox returned 200. The ctxpipe CLI never left the sandbox. The only model route was the local subscription
  proxy (reader, review and Haiku judge) and the GPT judge's ChatGPT-plan route, as in round 7.
- **Small sample.** 10, 8 and 6 items per category, one read each. 24 items can't rank arms within about 15 points.

## Files

- [`bakeoff/round12/`](../bakeoff/round12/): design, replay adapter, reader, forgetting, analysis and publish scripts.
- [`round12_scorecard.json`](round12_scorecard.json), [`round12_grades_by_question.json`](round12_grades_by_question.json),
  [`round12_forgetting.json`](round12_forgetting.json): scores, labels, stages and counts only.
