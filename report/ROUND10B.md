# Round 10b: routing queries by question type (arm E, missed in round 10)

Arm E was approved for [round 10](ROUND10.md) during that round, but round 10 finished and was published without
it. This round runs it alone, on round 10's harness, question sets, reader, judges and stored control results,
unchanged.

The idea: a question about the **current** state of something ("what is my current ...") should see only the latest
note per topic, so the reader isn't shown superseded values. A question about **history** needs every version, so it
keeps the control's retrieval. A deterministic keyword classifier decides which is which. It makes no LLM calls at
store time or at query time.

**Pre-registration.** The classifier keywords, the grouping rule, the reuse rule and round 10's success rule were
frozen in [DESIGN.md](../bakeoff/round10b/DESIGN.md) and committed (`af16da5`) before arm E's labels were computed on
the round's questions and before any reader or judge call for E. That commit is kept in the history of this round's
PR. **E was pre-registered after round 10's arms A-D had been scored and published**, by someone who had seen those
results.

## Short version

- **No effect.** On the 78 LongMemEval-S knowledge-update questions, control (round 10's arm A) scored **92.8%** and
  arm E **92.1%**: -0.8 points paired, 95% CI -2.1 to 0.0. The guard set of 78 other questions was unchanged (74.1%
  for both, difference 0.0). Under the pre-registered rule this is **no effect**. The GPT judge agrees: -0.3 (CI -0.8
  to 0.0) on knowledge-update, 0.0 on the guard.
- **The classifier rarely fires on the questions it was meant for.** It labelled only **15 of 78** knowledge-update
  questions STATE. 52 had no cue word at all ("How many bikes do I own?") and fell to the HISTORY default; 11 more
  matched a history cue ("before", "first", a date). On the guard it labelled 77 of 78 HISTORY, which is correct
  routing. Against the LME category it routed 92 of 156 questions correctly (15/78 and 77/78).
- **When it fired, there was nothing left to gain.** Control already scored **98.7%** on the 15 STATE questions. The
  latest gold session was already in control's context for 77 of 78 knowledge-update questions.
- **The filter changed only 6 contexts.** It dropped 21 hits per STATE question on average, but on 9 of the 15 every
  dropped hit fell beyond the 33,000-character budget, so the context came out byte-identical. Of the 6 changed
  contexts, only one lost an older gold session (scored 1.0 in both arms). On the other five the filter swapped
  distractor sessions. The older and newer gold sessions usually match different question keywords, so the topic key
  keeps both. On those 6 questions E was -10.0 points (CI -23.3 to 0.0, 2 worse, 0 better), driven by one pair of
  questions (`2133c1b5` and its abstention twin) where the reader hedged between two stated durations.
- **The private changed-fact set shows no significant difference** (15 items, aggregates only; see
  [Secondary set](#secondary-private-set)).
- **Cost: 0 LLM calls to store or route.** Scoring took 110 Haiku calls and 55 GPT calls, all on the Claude
  subscription and the ChatGPT plan, for $0.

## Design

### Arm E

- **Classifier** (question text only). HISTORY cues, case-insensitive: `before`, `used to`, `originally`, `first`,
  `when did`, `earlier`, `previously`, `ago`, `yesterday`, `last week|month|year|weekend`, weekday names, a year, a
  numeric date, an ordinal day; plus capitalised month names and abbreviations ("May I/we/you" excluded). STATE cues:
  `now`, `currently`, `current`, `latest`, `still`, `these days`, `at the moment`, and `what/where/who is my`. **HISTORY
  if any history cue matches; else STATE if any state cue matches; else HISTORY.** HISTORY wins ties because it is
  the control's retrieval, so a mixed question keeps every version.
- **HISTORY:** identical to arm A (round 10's BM25 ranking and round 6's context assembly, 33,000 characters).
- **STATE:** the same BM25 hit list as A, then **latest note per topic**, then A's assembly unchanged. A hit's topic
  key is the set of question keywords (vault index tokenizer and stop list) that appear in its session text. Among
  hits with the same non-empty key, only the latest (session date, then haystack position) is kept. Hits with an
  empty key are kept. Kept hits keep their BM25 order, and lower-ranked hits move up into the freed budget. If the
  filter left nothing, A's ranking would be used. That fallback never fired.

### Control, reuse rule, sets

- **Control:** round 10's stored A_r1..A_r5 reads and both judges' labels, unchanged. Round 10 produced them the same
  day, with the same proxy, reader and prompts.
- **Reuse rule (pre-registered):** where E's context is byte-identical to A's, E's read and labels for run r are A's
  records for run r, copied and tagged `reused_from: A`. That covers all HISTORY questions and the STATE questions
  whose filter changed nothing inside the budget. Only the 6 changed public contexts (and 5 private ones) were read
  and judged fresh. Identical input has the same answer distribution, so any difference comes from the changed
  contexts alone. The full-set differences below include the reused questions at exactly zero difference, which
  makes the full-set CI tighter than an independent re-read of 156 questions would. The changed-only numbers are
  given as well.
- **Sets, reader, judges, runs:** round 10's 78 knowledge-update and 78 guard questions; Haiku reader (round 6 / 8d
  prompt, `max_tokens` 1500); Haiku judge (LongMemEval's official `get_anscheck_prompt`) and GPT judge
  (`gpt-6.1-sol`, same prompt); 5 runs. Bootstrap over questions, 10,000 resamples, seed 6 passed explicitly.

## Results

### Routing labels

| Set | STATE | HISTORY (cue) | HISTORY (default) | Routed as its LME category | Changed contexts |
|---|---|---|---|---|---|
| Knowledge-update (78) | 15 | 11 | 52 | 15 | 6 |
| Guard (78) | 1 | 28 | 49 | 77 | 0 |

- **Cues that fired on knowledge-update:** `currently` 9, `before` 5, `current` 4, `now` 2, `first` 2, `what is my`
  2, `previously` 2, and one each of `earlier`, a date, a year and a weekday.
- **Guard false positive:** the only STATE question is a temporal-reasoning one that asks for trips "from earliest to
  latest". Its filter dropped hits only past the budget, so its context was unchanged.
- Labels per question: [`round10b_route_labels.json`](round10b_route_labels.json).

### Knowledge-update and guard (5 runs)

| | A (control) | E | E - A paired (95% CI) | better / worse |
|---|---|---|---|---|
| Haiku, knowledge-update | 92.8 | 92.1 | -0.8 (-2.1 to 0.0) | 0 / 2 |
| Haiku, guard | 74.1 | 74.1 | 0.0 (0.0 to 0.0) | 0 / 0 |
| GPT, knowledge-update | 93.6 | 93.3 | -0.3 (-0.8 to 0.0) | 0 / 1 |
| GPT, guard | 80.8 | 80.8 | 0.0 (0.0 to 0.0) | 0 / 0 |
| Haiku, knowledge-update, 6 changed contexts only | | | -10.0 (-23.3 to 0.0) | 0 / 2 |
| GPT, knowledge-update, 6 changed contexts only | | | -3.3 (-10.0 to 0.0) | 0 / 1 |

Per-run accuracy under Haiku, knowledge-update: A 94.9 / 89.7 / 94.9 / 94.9 / 89.7, E 94.9 / 89.7 / 93.6 / 93.6 /
88.5. The control numbers match round 10's published scorecard exactly.

### Verdict (pre-registered rule, Haiku judge)

**No effect.** The knowledge-update CI does not lie above 0. The guard passes: its CI upper bound is 0.0 and its
difference of 0.0 is within the threshold of -4.22 (2 x control's guard run SD of 2.11). The GPT judge's
knowledge-update CI also includes 0.

## Why it didn't move

1. **Cue words are rare in knowledge-update questions.** Most ask the current value without saying "current": "How
   many ... do I have?", "What time do I ...?". The HISTORY default sends those to A's retrieval. Present-tense
   detection ("do I have") would raise recall, but it would also catch many guard questions and was not
   pre-registered.
2. **No headroom where it fired.** The 15 STATE questions are the easy ones: control already scored 98.7% on them.
3. **The topic key rarely groups the old and new value together.** Older and newer gold sessions usually match
   different subsets of the question's keywords, so both survive the filter. The filter mostly removes distractors
   that share a keyword set, and most of those already sit outside the 33,000-character budget.

## Secondary (private) set

Round 10's 15 private changed-fact items (round 7 U1-U8, round 5b C01-C07) with round 10's frozen captures, readers
and judges. Aggregates only. The classifier labelled 7 of 15 STATE, and E's context differed from control's on 5.

| | A | E | E - A (95% CI) |
|---|---|---|---|
| Haiku judge, all 15 | 74.0 | 73.3 | -0.7 (-11.3 to +6.7) |
| GPT judge, all 15 | 77.3 | 73.3 | -4.0 (-19.3 to +6.0) |
| Haiku, U1-U8 | 68.8 | 72.5 | +3.8 (0.0 to +11.3) |
| Haiku, C01-C07 | 80.0 | 74.3 | -5.7 (-24.3 to +5.7) |

Neither difference is significant. Round 10 showed that 15 items swing a few points on identical inputs.

## LLM calls

| | Count |
|---|---|
| Store-time and routing calls | **0** |
| Public reader (Haiku), 6 changed contexts x 5 runs | 30 |
| Public Haiku judge | 30 |
| Public GPT judge | 30 |
| Private reader (Haiku), 5 changed contexts x 5 runs | 25 |
| Private Haiku judge (round 7 judge 5, round 6 judge 20) | 25 |
| Private GPT judge | 25 |
| Reused from control per run (public / private) | 150 / 10 |

Counts are from the proxy usage log by tag and from the result files. There were 0 errors. Weekly Claude
subscription use stayed at 20.7%. Cost: $0.

## Caveats

- **Pre-registered after A-D were seen.** The classifier list came from the task spec, and the grouping rule was
  written down before any E label was computed. The choice to run it at all, though, came after round 10's results.
- **Reused control reads.** The full-set CIs treat the 150 unchanged questions as exact zeros (see the reuse rule).
  That makes the full-set CI narrower than a fresh re-read would. It does not change the direction: no changed
  question improved.
- **One routing rule, one grouping rule.** A wider STATE detector or an entity-level key (for example the noun after
  "my") might fire more often. Neither was pre-registered, so neither is claimed. With control at 92.8% and the
  oracle overlay in round 10 at 94.6%, any such variant has about two points to find on this benchmark.

## Files

- Code (frozen before scoring): [`bakeoff/round10b/`](../bakeoff/round10b/). `DESIGN.md`, `route.py` (classifier,
  grouping, contexts, reuse prefill), `stats10b.py` (uses round 10's `stats.py` functions), `private10b.py` (uses
  round 10's `private.py`).
- Scorecard: [`round10b_scorecard.json`](round10b_scorecard.json): `stats10b.py --seed 6 --runs 1,2,3,4,5` output,
  routing counts, call counts and private aggregates.
- Per-question 5-run means for A and E (public question ids only):
  [`round10b_grades_by_question.json`](round10b_grades_by_question.json).
