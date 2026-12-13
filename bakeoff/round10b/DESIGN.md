# Round 10b (arm E, query routing by question type): frozen design

Frozen 2026-12-13, before arm E's labels were computed on the round's questions and before any reader or judge call
for arm E. Committed before scoring; the commit hash is the pre-registration record. Code in this directory
(`route.py`, `stats10b.py`, `private10b.py`) is frozen with it.

**Timing caveat.** Arm E was approved for round 10 but that round finished without it. It is pre-registered here
**after** round 10's arms A-D were scored and published (report/ROUND10.md). Its design was written by someone who had
seen those results; the report says so.

## Hypothesis

Questions about the current state of something ("what is my current ...") are better answered when the context holds
only the latest note per topic, so the reader is not shown superseded values. Questions about history need every
version, so they keep the control's retrieval. Routing is decided by a deterministic keyword classifier: 0 LLM calls
at store time and at query time.

## Arm E

1. **Classifier** (`route.classify`, applied to the question text only):
   - HISTORY cues (case-insensitive): `before`, `used to`, `originally`, `first`, `when did`, `earlier`,
     `previously`, `ago`, `yesterday`, `last week|month|year|weekend`, weekday names, a year `19xx|20xx`, a numeric
     date `d/m` or `d/m/yy(yy)`, an ordinal day `1st..31st`; plus capitalised month names and their abbreviations
     (case-sensitive; "May I/we/you" excluded as the modal verb).
   - STATE cues (case-insensitive): `now`, `currently`, `current`, `latest`, `still`, `these days`, `at the moment`,
     and present-tense `what is my` / `where is my` / `who is my` (also `what's/where's/who's my`).
   - Rule: **HISTORY if any HISTORY cue matches; else STATE if any STATE cue matches; else HISTORY** (default).
     HISTORY wins ties because HISTORY is the control's retrieval, so a mixed question keeps every version.
2. **HISTORY questions:** identical to arm A (round 10's BM25 ranking and context assembly, 33,000-char budget).
3. **STATE questions:** the same BM25 hit list as A (round 10's `results/ranked.jsonl`: every session matching at
   least one query keyword, BM25 order), then **latest note per topic**, then A's assembly unchanged:
   - **Topic key** of a hit = the set of the question's keywords (vault index `keywords()` with its stop list, lower
     case) that occur as tokens (vault index `TOKEN_RE`, stripped of `.-#`, lower case) in the hit's session text.
   - Among hits with the same non-empty key, only the **latest** is kept: largest session date, then largest
     haystack position. Hits with an empty key (matched only through the FTS tokenizer) are kept unchanged.
   - Kept hits keep their BM25 order. Lower-ranked hits move up into the freed budget.
   - If the filter leaves no hit, A's ranking is used (fallback).

## Question sets, reader, judges, runs (round 10, unchanged)

- 78 LongMemEval-S knowledge-update questions and the 78-question guard set (`common10.guard_ids()`).
- Reader: round 10's `read_judge.read` (round 6 / 8d `READER_T`, Haiku via the subscription proxy, max_tokens 1500),
  tag `r10-read-E`. Judges: round 10's Haiku judge (official `get_anscheck_prompt`) and GPT `gpt-6.1-sol` (ChatGPT
  plan, `HERMES_HOME` unset). 5 reader runs, each judged by both.
- **Control:** round 10's stored A_r1..A_r5 reads and labels, used unchanged (same proxy, reader, prompts and judges;
  produced the same day).
- **Reuse rule (pre-registered):** where E's context is byte-identical to A's (all HISTORY questions, and STATE
  questions whose filter drops nothing that would have entered the budget), E's read and both judge labels for run r
  are A's records for run r, copied and tagged `reused_from: A` (`route.py prefill`). Only changed contexts are read
  and judged. Identical input means the same distribution, so this isolates the effect to the changed contexts; the
  report gives the number of changed contexts and the paired difference on those alone as well as on the full sets.
- **Private secondary set:** round 10's U1-U8 and C01-C07 (aggregates only), round 10's frozen captures, readers and
  judges (`private10b.py`, which calls round 10's `private.py`). STATE items: the stored hit blocks are filtered with
  the same rule (topic key from each hit's stored excerpt; date from the note's frontmatter), re-numbered, cut to
  33,000 chars. Same reuse rule. 5 runs.

## Statistics and success rule (round 10's, unchanged)

Per question, the mean judge label over the 5 runs. Bootstrap over questions, 10,000 resamples, seed 6 passed
explicitly (`stats10b.py --seed 6`); paired bootstrap for E minus A.

Arm E **works** only if, under the primary (Haiku) judge:

1. its knowledge-update paired 95% CI against A lies entirely above 0, **and**
2. the guard shows no drop beyond noise: guard paired CI upper bound >= 0 and guard mean difference >=
   -max(2.0 points, 2 x A's run-to-run SD of guard accuracy).

Otherwise it is no effect, or harm if the knowledge-update CI lies below 0 or the guard fails. GPT judge differences
are reported beside Haiku's; a "works" verdict whose GPT knowledge-update CI includes 0 is flagged not robust.

**Also reported:** label counts per set; routing accuracy against the LME category (STATE counts as correct on
knowledge-update questions, HISTORY on every other type; a proxy, since some non-KU questions are about the present);
STATE label counts by LME type; hits dropped by the filter; fallbacks; LLM calls by proxy tag (0 at store and query
time; reader and judge calls only for changed contexts).

## Constraints

$0: subscription Haiku through round 10's local proxy and the ChatGPT plan only. Sandbox `HERMES_HOME`; no live
config, memory, plugin or vault change. Round 10's quota probe and `results/STOP` file apply. All jobs resume from
append-only logs. Round 10's result files are read, never rewritten; E writes new files (`*/E_r*.jsonl`,
`ctx/E.jsonl`, `route_labels.json`, `summary_10b.json`, `private/results/r10b/`).
