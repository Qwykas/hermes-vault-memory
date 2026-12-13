# Round 10 (current-value overlay): frozen design

Frozen 2026-12-13, before any reader or judge call of this round. Committed before scoring; the commit hash is the
pre-registration record. Code in this directory (`common10.py`, `overlay_build.py`, `read_judge.py`, `stats.py`) is
frozen with it: prompts, predicate list, change-phrase pattern, trigger rule, budget and statistics.

## Hypothesis

A small derived table of current values (entity, predicate, value, source session, date; one value per entity and
predicate, so a new row closes the old one), laid over the unchanged raw notes and BM25, improves answers to questions
whose facts changed over time. BM25 still searches the raw notes. When a retrieved session holds a superseded value,
the newer source session and the current-value row are put into the context next to it. The notes never change and
the table can be rebuilt from them at any time.

## Arms (same reader, same judge, same run)

| Arm | Overlay source | LLM calls to build |
|---|---|---|
| A control | none: the vault as it is (one note per session, SQLite FTS5 BM25, round 6 context assembly) | 0 |
| B narrow backfill | Haiku extracts rows from each session whose user turns contain an explicit state-change phrase | 1 per such session (deduplicated by content hash) |
| C decision-time write (simulated) | sessions replayed in date order; after each one, Haiku gets a `write_fact` tool and sees only that session plus the current table | 1 per session |
| D oracle (knowledge-update only) | gold: one row per gold evidence session, the latest carrying the gold answer, earlier ones closed | 0 |

Arm C is a **simulation** of writing at decision time. A replay has no live agent intent; the report labels it so.

**Fixed predicate list (B and C):** `rule_or_decision`, `owner`, `location`, `status`, `preference`, `plan_or_date`,
`quantity`, `item_in_use` (definitions in `common10.PREDICATES`). Arm D uses `status`.

**Arm B rules.** A session is sent to the extractor only if its user turns match `common10.CHANGE_RE` (explicit
state-change phrases: "now", "no longer", "switched to", "changed", "moved", "used to", "just got", "added",
"upgraded", ...). The extractor must quote the change phrase; a row is kept only if that phrase appears verbatim in
the session's user turns and itself matches `CHANGE_RE`. B rows are marked as changes.

**Arm C rules.** The agent sees the session (same trimmed text as B) and the current table (newest 150 rows). It may
call `write_fact(entity, predicate, value, source_session_id)` up to 10 times; no change phrase is required. The
source session recorded is the session being replayed. Session ids shown to the agent are neutral (`s000`...),
because LongMemEval ids contain "answer".

**Extractor input (B and C).** User turns up to 3,000 chars each, assistant turns up to 300 chars each, whole session
up to 16,000 chars.

**Table semantics.** Rows are applied in session-date order. Entity keys are normalised (lower case, punctuation and
leading "my/the/user's" dropped). A row with a different value (normalised) closes the open row for the same key; the
same value is a no-op.

## Retrieval and context assembly (identical for B, C and D)

The BM25 ranking is computed once per question and shared by every arm (it equals round 6's vault ranking; the arm A
contexts are byte-identical to round 6's stored vault contexts for all 156 questions). Arm A is round 6's assembly:
sessions in rank order until 33,000 chars, then shown in date order in the official LongMemEval format.

Arms B, C and D walk the same ranking. A key counts as **changed** if it has two or more rows, or its only row was
recorded from an explicit change statement (B and D rows). For each picked session S, a changed key whose current row
comes from a later session T **fires** when (1) S is the source of an older, closed row of that key, or (2) S's text
contains every content word of the key's entity. Clause 2 is needed because a narrow backfill only writes rows for the
session that announces the change, never for the session that stated the old value. For every firing key (at most 5
per session, newest first) a one-line note is appended to S's block:

    [Current-value overlay: <entity> / <predicate> was updated to "<value>" in the session dated <date>. The value
    stated in this session is superseded.]

and T is taken next in the walk if it is not already in. The 33,000-char budget includes the notes, so the overlay
changes what fills the budget, not its size.

## Question sets (fixed)

1. **Primary (public):** all 78 LongMemEval-S knowledge-update questions (including 6 abstention), from the cleaned
   file used in rounds 6 and 8d.
2. **Guard (public):** 78 non-knowledge-update questions, `random.Random(6).sample(sorted(ids), 78)`
   (`common10.guard_ids()`). Arm D is not run on the guard set (it has no gold current values there; its overlay would
   be empty and its context identical to A's).
3. **Secondary (private):** round 7's 8 superseded-instruction scenarios (U1-U8) and the 7 changed-fact questions of
   round 5b (C01-C07, same text in round 6). Arms A, B and C only. B and C are built once over the 321 private
   session notes (the vault both rounds searched; round 7's 3 forgetting notes excluded) in date order, with the same
   prompts and rules (note text cut to 16,000 chars; the notes do not separate user and assistant turns cleanly, so
   arm B's change-phrase checks use the whole note). Arm A is the frozen padded vault capture of the item's round
   (round 7 for U, round 6 for C: top 40 notes, 6,000-char excerpts) cut to 33,000 chars, byte-identical to those
   rounds; the current index code ranks slightly differently past rank ~28, so B and C walk the stored hit order
   rather than re-searching. Same trigger rule; a pulled note enters as its best 6,000-char excerpt for the query.
   Readers and judges are the ones those rounds used (round 7 prompts for U1-U8, round 6's reader and judge for
   C01-C07, GPT second judge in both). Only aggregates are published.

## Reader, judges, runs

- Reader: round 6 / 8d LongMemEval reader prompt (`READER_T`), Claude Haiku via the local subscription proxy,
  `max_tokens` 1500. At least 3 reader runs per arm; 5 if the weekly quota is under 50% after run 3.
- Judge 1 (primary): LongMemEval's official `get_anscheck_prompt` (per type, abstention variant), sent to Haiku.
- Judge 2: the same prompt on `gpt-6.1-sol` over the ChatGPT plan, as round 8d.
- Every LLM call is logged by the proxy with a per-arm tag (`r10-B-extract`, `r10-C-replay`, `r10-read-<arm>`,
  `r10-judge-haiku`) and counted per arm in the report.

## Statistics and success rule (pre-registered)

Per question, the mean judge label over the runs both arms share. Bootstrap over questions, 10,000 resamples, seed 6
passed explicitly (`stats.py --seed 6`); paired bootstrap for each arm minus A.

An arm **works** only if, under the primary (Haiku) judge:

1. its knowledge-update paired 95% CI against A lies entirely above 0, **and**
2. the guard set shows no drop beyond noise: the guard paired CI's upper bound is at or above 0 and the guard mean
   difference is no worse than -max(2.0 points, 2 x the control's run-to-run SD of guard accuracy).

Otherwise it is reported as no effect, or as harm if the knowledge-update CI lies below 0 or the guard fails. The GPT
judge's differences are reported beside Haiku's; if the GPT judge's knowledge-update CI includes 0, a "works" verdict
is flagged as not robust to the judge. Arm D is a ceiling for the mechanism, not a candidate.

## Constraints

$0: subscription Haiku through the local proxy and the ChatGPT plan only; no paid API, no provider switch. Sandbox
`HERMES_HOME`; no live config, memory, plugin or vault change. Quota is probed (zero-inference `get_usage`) and logged
in `logs/quota.jsonl`; a `results/STOP` file halts new calls at a 75% weekly stop line and for the scheduled Monday
assessment pause. All jobs resume from their append-only logs.
