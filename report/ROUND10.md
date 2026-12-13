# Round 10: a current-value overlay on changed-fact questions

In a public discussion about memory for agents, the repo owner said he would test this design. Keep the raw notes and
BM25 search exactly as they are, and add a small derived table of **current values** on top: entity, predicate,
value, source session and date, with one value per entity and predicate, so a new row closes the old one. At query
time BM25 still searches the raw notes. When a retrieved session states a value that has since been superseded, the
newer source session and the current-value row are put into the context next to it. The notes never change, and the
table can be rebuilt from them at any time.

This round tests whether that overlay improves answers to questions whose facts changed over time. It compares two
ways of building the table, plus an oracle table, against the unchanged vault, with the same reader, judges and run
for every arm. The design, prompts, predicate list, trigger rule and success rule were frozen and committed
([DESIGN.md](../bakeoff/round10/DESIGN.md), commit `f392129`, plus `9684163` for the private-set harness) before any
reader or judge call. Both commits are kept in the history of PR #33, which landed on main as one squash commit.

Arm E (routing queries by question type) was approved for this round but not run in it. It ran afterwards as
[round 10b](ROUND10B.md): no effect (-0.8 points on knowledge-update, CI -2.1 to 0.0).

## Short version

- **Neither overlay helped. The decision-time variant hurt.** On the 78 LongMemEval-S knowledge-update questions,
  control (the vault as it is) scored **92.8%**. The narrow backfill (arm B) scored **90.3%**: -2.6 points paired, 95% CI
  -6.4 to +0.5, which is **no effect**. The simulated decision-time write (arm C) scored **82.1%**: -10.8 points, CI -18.2
  to -3.8, which is **harm**. Arm C also lost 8.7 points on the guard set of other question types (CI -14.6 to -3.3).
- **Even a perfect table barely moves the score.** The oracle overlay (arm D), built from the gold answers, scored
  **94.6%**: +1.8 points, CI -1.5 to +5.1. Control already has every gold session in its context for 74 of the 78
  questions. Given the session dates, the Haiku reader already picks the latest value most of the time. There were
  about five points of headroom, and a correct table recovered only some of them.
- **Arm C hurt by crowding out evidence.** Its table averaged 76 rows a question and fired on 71 of 78. The newer
  sessions it pulled in used up the fixed 33,000-character budget. On the 18 knowledge-update questions where that
  pushed a gold session out of context, arm C lost 37.8 points. On the other 60 it lost 2.7.
- **Arm B's rows were mostly about the wrong things.** The narrow backfill wrote a row for the latest gold session on
  only 22 of 72 answerable questions. When its notes fired, they were usually off topic: a note about the user's
  phone case attached to a fishing question, for example. Where arm B changed the context (22 questions), it lost 10.0
  points. On the 56 it left alone, it moved 0.4.
- **Both judges agree.** The GPT judge (`gpt-6.1-sol`, round 8d's judge) gives the same verdicts: B -1.3 (CI -4.1 to
  +0.8), C -9.0 (CI -15.9 to -2.8), D +0.8 (CI -1.0 to +3.3).
- **The private changed-fact set shows no significant difference either** (15 items, aggregates only; see
  [Secondary set](#secondary-private-set)).
- **Cost.** Building the tables took **3,014** Haiku calls for arm B and **7,409** for arm C (about 9.9M and 52.7M
  tokens). The notes-only path (A) and the oracle (D) take **0**. Nothing is added at query time. Everything ran on the
  Claude subscription and the ChatGPT plan, and cost $0.

**Verdict, under the rule registered before scoring:** arm B, **no effect**. Arm C, **harm**. The oracle shows the
ceiling for this mechanism on LongMemEval-S is small: +1.8 points, not significant. On this benchmark, with this
reader, the current-value overlay does not earn its build cost.

## Design

### Arms

| Arm | Overlay source | Build calls |
|---|---|---|
| A control | none: one note per session, SQLite FTS5 BM25, round 6's context assembly | 0 |
| B narrow backfill | Haiku extracts rows from sessions whose user turns contain an explicit state-change phrase. A row is kept only if its quoted change phrase is verbatim in the session. | 3,014 |
| C decision-time write (**simulated**) | Sessions are replayed in date order. After each one, Haiku gets a `write_fact` tool and sees only that session plus the current table. | 7,409 |
| D oracle (knowledge-update only) | One row per gold evidence session. The latest row carries the gold answer, and the earlier ones are closed. | 0 |

**Arm C is a simulation.** A replay has no live agent intent: the model writes facts after reading a finished
session, rather than at the moment it decides something during a real conversation. It approximates writing at
decision time. It is not the real thing.

**Fixed predicates (B and C):** `rule_or_decision`, `owner`, `location`, `status`, `preference`, `plan_or_date`,
`quantity`, `item_in_use`. These are single-valued: one current value per entity and predicate. Arm B also requires
an explicit change phrase ("now", "no longer", "switched to", "moved", "used to", "just got", "added", "upgraded",
...). Arm C does not. Its agent may write up to 10 facts per session.

### Retrieval and context (identical for B, C and D)

All arms share one BM25 ranking per question. That ranking equals round 6's vault ranking: arm A's contexts are
byte-identical to round 6's stored vault contexts for all 156 questions. Arm A is round 6's assembly. It takes
sessions in rank order until 33,000 characters, then shows them in date order in the official LongMemEval format.

Arms B, C and D walk the same ranking. A key counts as changed if it has two or more rows, or if its one row came from
an explicit change statement. For each session S the walk picks, a changed key fires when its current row comes from
a later session T and either:

1. S is the source of an older row of that key, or
2. S's text contains every content word of the key's entity.

Rule 2 exists because a narrow backfill writes rows only for the session that announces the change. When a key fires,
a one-line note goes into S's block (`[Current-value overlay: <entity> / <predicate> was updated to "<value>" in the
session dated <date>. ...]`), and T is taken next. There are at most 5 notes per session. The 33,000-character budget
includes the notes, so the overlay changes what fills the budget, not its size.

### Question sets

1. **Primary:** all 78 LongMemEval-S knowledge-update questions, 6 of them abstention questions. Same file as rounds
   6 and 8d.
2. **Guard:** 78 non-knowledge-update questions, `random.Random(6).sample(...)`. The sample has 31
   temporal-reasoning, 18 multi-session, 16 single-session-user, 9 single-session-assistant and 4
   single-session-preference questions. Arm D is not run here, because there are no gold current values.
3. **Secondary (private):** round 7's 8 superseded-instruction scenarios and round 5b's 7 changed-fact questions.
   Arms A, B and C only. Aggregates only.

### Reader, judges, statistics

- **Reader:** round 6 and 8d's LongMemEval prompt, run by Claude Haiku through the local subscription proxy,
  `max_tokens` 1500.
- **Judge 1 (primary, as the task specified):** LongMemEval's official `get_anscheck_prompt`, run by Haiku.
- **Judge 2:** the same prompt on `gpt-6.1-sol` over the ChatGPT plan.
- **Runs:** 5 reader runs per arm. The design called for 5 if weekly quota stayed under 50% after run 3; it peaked at
  20.5%.
- **Statistics:** per-question means over the 5 runs, then a paired bootstrap over questions (10,000 resamples, seed 6
  passed explicitly).

**Success rule (registered before scoring).** An arm works only if both of these hold:

- Its knowledge-update gain over control has a paired 95% CI entirely above 0.
- The guard set shows no drop beyond noise: the guard CI's upper bound is at least 0, and the mean drop is no worse
  than max(2.0, 2 × the control's run-to-run SD). That threshold came out at -4.2 points.

## Results

### Knowledge-update (78 questions, 5 runs)

| Arm | Haiku judge | 95% CI | per run | GPT judge | 95% CI |
|---|---|---|---|---|---|
| A control | **92.8** | 87.9–96.7 | 94.9 89.7 94.9 94.9 89.7 | **93.6** | 88.2–97.9 |
| B narrow backfill | **90.3** | 84.4–95.1 | 92.3 89.7 87.2 89.7 92.3 | **92.3** | 86.4–97.4 |
| C decision-time (sim.) | **82.1** | 74.4–89.0 | 83.3 79.5 84.6 82.1 80.8 | **84.6** | 76.7–91.8 |
| D oracle | **94.6** | 89.7–98.5 | 93.6 96.2 96.2 92.3 94.9 | **94.4** | 88.7–98.7 |

Paired differences against control, Haiku and GPT judges side by side ("better/worse" counts questions whose
5-run mean went up or down):

| Arm | Haiku diff | 95% CI | better / worse | GPT diff | 95% CI | better / worse |
|---|---|---|---|---|---|---|
| B | **-2.6** | -6.4 to +0.5 | 6 / 9 | **-1.3** | -4.1 to +0.8 | 3 / 4 |
| C | **-10.8** | -18.2 to -3.8 | 6 / 19 | **-9.0** | -15.9 to -2.8 | 1 / 12 |
| D | **+1.8** | -1.5 to +5.1 | 11 / 4 | **+0.8** | -1.0 to +3.3 | 2 / 1 |

### Guard (78 non-knowledge-update questions, 5 runs)

| Arm | Haiku judge | 95% CI | GPT judge | 95% CI |
|---|---|---|---|---|
| A control | **74.1** | 64.9–82.6 | **80.8** | 71.8–88.7 |
| B | **72.8** | 63.1–81.8 | **80.0** | 70.5–88.2 |
| C | **65.4** | 55.1–75.1 | **71.5** | 61.3–81.0 |

| Arm | Haiku diff | 95% CI | GPT diff | 95% CI |
|---|---|---|---|---|
| B | **-1.3** | -4.9 to +1.5 | **-0.8** | -3.8 to +1.5 |
| C | **-8.7** | -14.6 to -3.3 | **-9.2** | -16.2 to -3.3 |

### Verdicts (pre-registered rule, Haiku judge; GPT judge agrees)

| Arm | KU CI above 0? | Guard within noise? | Verdict |
|---|---|---|---|
| B narrow backfill | no (-6.4 to +0.5) | yes (-1.3, threshold -4.2) | **no effect** |
| C decision-time (simulated) | no; the CI is entirely below 0 | no (-8.7) | **harm** |
| D oracle | no (-1.5 to +5.1) | not run | ceiling: **no significant effect even with gold rows** |

## Why it didn't work

**There was little to fix.** The vault already does well on LongMemEval-S knowledge-update questions. Control had
every gold session in context for 74 of 78 questions, and its Haiku score of 92.8% left about five points of headroom.
Only 15 questions had a 5-run mean below 1.0, and only 3 had one below 0.5. The sessions carry their dates, and the
reader mostly works out the latest value on its own. Round 8d found the same pattern: the vault and WOS tie on this
category.

**The oracle shows the ceiling.** With gold rows, the overlay changed the context on 61 of 78 questions, and those
questions gained 3.6 points on average. Over all 78 that is +1.8, which is not significant. If a perfect table cannot clear the bar here,
no extracted table will.

**Arm C crowded out the evidence.** The replay agent wrote freely: 76 rows a question, with 29 of them later closed.
Its notes fired on 71 of 78 questions, and the pulled sessions displaced lower-ranked ones inside the fixed budget.
Contexts holding every gold session fell from 74 to 56. The loss is concentrated where that happened:

| Arm C, Haiku judge | Questions | Paired diff |
|---|---|---|
| KU, a gold session pushed out of context | 18 | **-37.8** |
| KU, gold sessions kept | 60 | -2.7 |
| Guard, a gold session pushed out | 6 | -63.3 |
| Guard, gold sessions kept | 72 | -4.2 |

So the harm comes mostly from where the context budget goes, and only slightly from the notes themselves. The design
pulled each superseding session into the walk. A variant that adds only the one-line note, with no pull, would avoid
the displacement. It was not pre-registered, so it was not run. Even so, D's ceiling bounds what it could gain here.

**Arm B wrote rows for the wrong sessions.** The change-phrase filter sent 3,008 unique session texts to the
extractor (the 156 haystacks hold 7,406 sessions, many repeated across questions). 978 returned facts. 1,046 rows
survived the verbatim-phrase check, and 483 were dropped because their quoted phrase was not verbatim in the session or
was not a change phrase. But the session that actually answers a knowledge-update question often states the new value without any
change phrase. Arm B wrote a row for the latest gold session on only 22 of the 72 answerable questions; arm C did on
71. 39 of B's 45 note firings came through the entity-word rule (rule 2), and most of the ones
inspected were off topic, such as "user's confidence / status" or "user's phone case / item_in_use" attached to
unrelated questions. Where B changed the context (22 questions) it lost 10.0 points. Where it
didn't (56), it moved +0.4. B fired on 4 of the 6 abstention questions. On two of them its note pushed the reader to answer instead of
abstaining: the 5-run means fell from 0.8 to 0.0 and from 1.0 to 0.2.

## Secondary (private) set

The secondary set has 15 items: 8 superseded-instruction scenarios from round 7, graded with round 7's prompts, and
7 changed-fact questions from round 5b, graded with round 6's reader and judge. Only aggregates are published.

The overlays were built once, over the 321 private session notes in date order. Arm B kept 6 rows from 270 notes sent;
arm C wrote 619 rows from 321 notes. Arm A is the frozen padded vault capture of each item's round, cut to 33,000
characters, so it is byte-identical to what those rounds read. The current index code ranks slightly differently past
rank 28, so B and C walk the stored hit order rather than re-searching.

| 5 runs, score % | A | B | C | B − A (95% CI) | C − A (95% CI) |
|---|---|---|---|---|---|
| Haiku judge, all 15 | 74.0 | 77.3 | 78.7 | +3.3 (-5.3 to +12.7) | +4.7 (-6.7 to +17.3) |
| GPT judge, all 15 | 77.3 | 79.3 | 82.7 | +2.0 (-5.3 to +10.0) | +5.3 (-3.3 to +16.0) |

Neither difference is significant. **Arm B's private number is noise by construction.** Its context differs from
control's on only 1 of the 15 items, because B's few notes all fell past the 33,000-character cut. So its +3.3 is
run-to-run reader variation on identical inputs. That is a useful scale for how far 15 items swing. Arm C changed all
15 contexts. Its +4.7 and +5.3 point the other way from the public result, but the 15-item CIs are wide, and on the
round 5b questions alone the GPT judge already scores control at 98.6%.

## LLM calls per arm

| | A | B | C | D |
|---|---|---|---|---|
| Table build, public (Haiku) | 0 | 3,014 | 7,409 | 0 |
| Table build, private (Haiku) | 0 | 270 | 322 | – |
| Query-time calls added | 0 | 0 | 0 | 0 |
| Reader, 5 runs (Haiku) | 780 | 780 | 780 | 390 |
| Haiku judge, 5 runs | 780 | 780 | 780 | 390 |
| GPT judge, 5 runs | 780 | 780 | 780 | 390 |

- **Build tokens:** B used 9.9M (input plus output) and C 52.7M.
- **Restart re-sends:** B's count includes 6 calls re-sent after a proxy restart (3,008 unique sessions). C's
  includes 8 (7,401 sessions replayed; 5 repeated session ids inside a haystack were replayed once). The private C
  count includes 1 re-send.
- **Private reader and judge calls:** 75 readers per arm, 120 round-7 Haiku judge calls, 105 round-6 Haiku judge
  calls and 225 GPT judge calls.
- **Errors and cost:** 0 proxy errors. All calls used the Claude subscription (Haiku) and the ChatGPT plan, for $0.
- **Quota:** weekly use went from 18.6% to 20.5%. The 5-hour window peaked at 13.9%.

## Caveats

- **Arm C is a simulation** of writing at decision time (see Design). A live agent that writes facts as it acts
  might write fewer, better-aimed rows. Even so, the oracle bounds the gain on this benchmark at about +2 points.
- **One benchmark, one reader.** LongMemEval-S knowledge-update questions are close to ceiling for the vault with a
  Haiku reader. A corpus where superseded values are retrieved without their replacements, or a weaker reader, could
  give the overlay more room. This round does not test either.
- **The trigger rule and budget handling were fixed in advance.** A note-only variant (no pulled session) or a
  stricter entity match might avoid arm C's displacement and arm B's off-topic notes. Neither was pre-registered, so
  neither is claimed.
- **Harness fix during the run.** The private GPT-judge step first failed on an import issue: round 7's judge module
  drops `bakeoff.*` from `sys.modules` while it loads. It was fixed by loading the module by file path. No prompt,
  label or score logic changed, and the reads it graded had already been recorded.

## Files

- Code (frozen before scoring): [`bakeoff/round10/`](../bakeoff/round10/). The files are `DESIGN.md`, `common10.py`
  (sets, overlay table, trigger rule, assembly), `overlay_build.py` (B, C, D builds), `read_judge.py`, `stats.py`,
  `private.py` and `calls.py`.
- Scorecard: [`round10_scorecard.json`](round10_scorecard.json). It holds `stats.py --seed 6 --runs 1,2,3,4,5` output,
  per-arm call counts and the private-set aggregates.
- Per-question means: [`round10_grades_by_question.json`](round10_grades_by_question.json), for public LongMemEval-S
  question ids only. These are the 5-run means per judge, set and arm, from which every number above can be
  recomputed.
