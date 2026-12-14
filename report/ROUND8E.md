# Round 8e: WOS rerun with `expand: true` and with Scroll 2

Round 8d ([ROUND8D.md](ROUND8D.md)) ran Wontopos WOS Tablet 2 on all 500 LongMemEval-S questions. Afterwards the vendor
told us two things. First, its own LongMemEval runs sent `expand: true` on `/memory/search`, a request option our run
did not send. Second, memories stored with Tablet 2 can be read with Scroll 2 right away, with no second ingest. All 500
round 8d stores had been deleted after scoring. The vendor offered to restore them from its backup, the owner asked it
to, and the vendor confirmed the restore on 2026-12-13. This round reran retrieval on the restored stores with the two
settings the vendor named, and changed nothing else: same 500 questions, same Haiku reader and prompt, same judge.

**Funding disclosure.** As in round 8d, this run used the vendor-provided credit left on the account ($116.08 at the
start, from the vendor's $300 grant and $100 top-up). This round used **$10.89**. We paid nothing and added no payment
method. The run itself changed no account or console setting. Separately, at the vendor's request, the owner turned
on the account's training-consent setting (Console → Security) on 2026-12-13, after the stores were restored. The
account only ever held public LongMemEval-S text. The vendor did not see any answers, grades or this report before
publication.

**Data.** As in round 8d, WOS only received public LongMemEval-S text (this round sent questions only; nothing was
stored). The whole request log was checked again (see [Privacy check](#privacy-check)). All 500 stores were deleted
again after scoring.

## Short version

- **`expand: true` did not raise the score.** Search with `verify: 3` and `expand: true` (arm F, the vendor's published
  LongMemEval setting) scored **90.4%**. Round 8d's `verify: 3` without `expand` scored 91.0% on the same stores. The
  paired difference is **-0.6 points (95% CI -2.6 to +1.6)**: 13 questions gained, 16 lost. That is a tie.
- **F still beats the vault clearly:** +12.4 points against round 8d's same-run vault control (78.0%), CI +8.8 to +16.0.
- **Scroll 2 at defaults is close to Tablet 2 at defaults, and below F.** Scroll 2 `/search` (arm G) scored **87.6%**
  (+1.4 against Tablet 2 search default, CI -0.8 to +3.6; +9.6 against the vault, CI +6.2 to +13.2). Scroll 2 `/recall`
  (arm G2) scored **86.2%** (+3.4 against Tablet 2 recall default, CI +0.4 to +6.4; +8.2 against the vault). F beat G by
  2.8 points (CI +0.4 to +5.4).
- **What `expand` changed.** Fewer user memories (22.3 against 46.8 a question), each longer (233 against 155
  characters), so the total context got smaller (10,900 against 12,400 characters). The evidence turn was in context
  for 97.3% of questions, against 99.0% without `expand`. Abstention improved by 2 questions (80.0 against 73.3); multi-
  session (-3.0) and temporal (-2.3) dipped, all within the error bars.
- **The gap to the vendor's 95.7% is still the reader and judge.** That figure used Claude Opus 5 at maximum effort as
  the reader, a reader-driven re-ask loop and a gpt-4o judge. Here the reader is Haiku and the judge `gpt-6.1-sol`, held
  fixed for every system. `expand: true` was the one request-side difference we had not tested, and it is not the gap.
- **Cost.** 500 retrievals cost $3.11 for F, $2.99 for G and $4.42 for G2. Deleting the stores again
  cost $0.30.

## Setup

Everything not listed here is round 8d's setup, unchanged ([ROUND8D.md, Setup](ROUND8D.md#setup)): the 500 stores
`r8d-q001` to `r8d-q500`, one per question, filled from each question's haystack; the question text as the query; the
reader context built from the engine's own order (user lane, then assistant lane) up to 33,000 characters; Claude
Haiku 5.5 on the Claude subscription as the reader with round 6's LongMemEval prompt and `max_tokens` 1500; and
LongMemEval's official `get_anscheck_prompt` on `gpt-6.1-sol` over the ChatGPT plan as the judge. Round 8d had no
Haiku judge, so neither does this round. Plain `urllib` again: no vendor SDK and no vendor code was run. The vendor's
docs (`llms.txt`) and the Scroll 2 report were read as data.

**Preflight.** Before any search we read the balance ($116.08) and called `/memory/stats` on all 500 stores. All 500
were present, and every store's `total_memories` matched the round 8d ingest ledger exactly (3,524,509 memories in
total, 0 mismatches). Memory IDs returned by search matched round 8d's too: 98.6% of F's memory IDs appear in round
8d's `verify: 3` results for the same question. So these are the round 8d stores, not a re-ingest.

**Arms.** One call per question. The arms were fixed in the run script before any answer was read.

| Arm | Model header | Call |
|---|---|---|
| F: search `verify: 3` + `expand: true` (vendor's LME setting) | `tablet-2` | `/memory/search {user_id, query, verify: 3, expand: true}` |
| G: Scroll 2 search at defaults | `scroll-2` | `/memory/search {user_id, query}` |
| G2: Scroll 2 recall at defaults | `scroll-2` | `/memory/recall {user_id, query}` |

The task named one Scroll 2 arm "at defaults". The docs say both "`/search`" and "for an LLM's context use `/recall`",
so we ran both, at their defaults, rather than pick one. The public docs also say that "models before Scroll 2 share
one memory per workspace" but "Scroll 2 keeps its own, so start a store on Scroll 2 rather than switching one", which
reads as if a Tablet 2 store would look empty to Scroll 2. In practice it did not: G returned memories for every
question, and 84.2% of its memory IDs also appear in round 8d's Tablet 2 default search for the same question. So
Scroll 2 read the Tablet 2 memories, as the vendor told us, but the stores were not written the way the docs
recommend for Scroll 2 (no time zone, no named speakers). G is the like-for-like comparison with F (same endpoint), and
G2 with round 8d's recall arm. The response header confirmed the model on every call (`X-WOS-Model: tablet-2` for F,
`scroll-2` for G and G2). Scroll 2's "rooms" (the last three days, by part of the day) were not searched, because these
stores have no time zone set. Setting one is a store write, and the haystacks are from 2023, so the rooms would hold
nothing. Scroll 2's search folded duplicates (6.5 a question on average) and returned fewer than 20 rows when it did.

**Cost pilot.** 10 questions per arm first, to price each arm before the full run: F 0.46 cents a question, G 0.34,
G2 0.62. The run script refused to start an arm unless the balance stayed above $20 plus 1.5 times the arm's estimate.
It never came close.

**Not reproduced, as in round 8d.** The vendor's reader-in-the-loop re-ask and its own reader prompt (paper appendix
A.3). Holding the reader fixed keeps the comparison one of retrieval.

**Statistics.** Paired bootstrap over questions, 10,000 resamples, seed 6. Round 8d's grades are reused unchanged for
its arms and for the vault control; the vault control is round 6's stored contexts, re-read and re-judged in round 8d.
F, G and G2 each had their own fresh reads and grades: no context was byte-identical to its round 8d counterpart.

## Results

Accuracy by LongMemEval question type (type counts include the 30 abstention questions, as in round 8d).

| Type (n) | F: `verify: 3` + `expand` | 8d `verify: 3` | G: Scroll 2 search | 8d search default | G2: Scroll 2 recall | 8d recall default | Vault, 8d run |
|---|---:|---:|---:|---:|---:|---:|---:|
| single-session-user (70) | **100.0** | 95.7 | 98.6 | 98.6 | 98.6 | 95.7 | 95.7 |
| single-session-assistant (56) | 92.9 | 94.6 | 96.4 | 96.4 | 98.2 | 98.2 | **100.0** |
| single-session-preference (30) | **96.7** | 93.3 | 90.0 | 93.3 | 86.7 | 83.3 | 83.3 |
| multi-session (133) | 82.0 | **85.0** | 76.7 | 75.9 | 74.4 | 69.9 | 55.6 |
| knowledge-update (78) | **94.9** | 93.6 | 92.3 | 91.0 | 91.0 | 88.5 | 91.0 |
| temporal-reasoning (133) | 88.7 | **91.0** | 85.7 | 81.2 | 83.5 | 78.9 | 72.9 |
| abstention (30, inside the rows above) | 80.0 | 73.3 | 80.0 | **86.7** | 76.7 | 73.3 | 83.3 |
| **All 500** | 90.4 | **91.0** | 87.6 | 86.2 | 86.2 | 82.8 | 78.0 |

Paired differences (95% CI), same 500 questions:

| Comparison | Difference | Gained / lost |
|---|---:|---:|
| F vs 8d `verify: 3` (does `expand` help?) | -0.6 (-2.6 to +1.6) | 13 / 16 |
| F vs 8d search default | +4.2 (+2.0 to +6.4) | 27 / 6 |
| F vs vault | +12.4 (+8.8 to +16.0) | 79 / 17 |
| G vs 8d search default (Scroll 2 vs Tablet 2, search) | +1.4 (-0.8 to +3.6) | 19 / 12 |
| G vs vault | +9.6 (+6.2 to +13.2) | 67 / 19 |
| G2 vs 8d recall default (Scroll 2 vs Tablet 2, recall) | +3.4 (+0.4 to +6.4) | 37 / 20 |
| G2 vs vault | +8.2 (+4.6 to +11.8) | 63 / 22 |
| G vs F | -2.8 (-5.4 to -0.4) | 14 / 28 |

Per type against the vault (paired, 95% CI), F: multi-session +26.3 (+17.3 to +35.3), temporal +15.8 (+8.3 to +23.3),
preference +13.3 (+3.3 to +26.7), single-session-user +4.3 (0.0 to +10.0), knowledge-update +3.8 (-2.6 to +10.3),
single-session-assistant -7.1 (-14.3 to -1.8). Against round 8d's `verify: 3`, no type moved beyond its error bars
(largest: single-session-user +4.3, CI 0.0 to +10.0; multi-session -3.0, CI -8.3 to +2.3).

One run per arm. Round 8d's vault control moved 1.0 point between round 6 and round 8d on identical contexts, so
F's -0.6 against round 8d's `verify: 3` is inside run-to-run noise.

### Retrieval, latency and cost

| Arm | Context chars (mean / max) | Memories (mean) | Evidence in context | WOS latency p50 / p95 | WOS output tokens / query | Credit for 500 queries |
|---|---:|---:|---:|---:|---:|---:|
| F: `verify: 3` + `expand` | 10,902 / 22,318 | 40.8 | 97.3% | 2.00 s / 3.06 s | 2,013 | $3.11 |
| 8d `verify: 3` | 12,405 | 65.4 | 99.0% | 1.44 s / 3.11 s | 2,132 | $3.29 |
| G: Scroll 2 search | 5,096 / 11,886 | 15.9 | 91.0% | 0.39 s / 1.23 s | 965 | $2.99 |
| 8d search default | 4,913 | 25.9 | 95.8% | 1.03 s / 2.46 s | 846 | $1.36 |
| G2: Scroll 2 recall | 5,695 / 7,592 | 18.5 | 88.5% | 0.31 s / 0.83 s | 1,443 | $4.42 |
| 8d recall default | 4,104 | 20.0 | 93.9% | 0.28 s / 0.91 s | 802 | $1.30 |

"Evidence in context" is round 8d's loose check: a question counts if the first 200 characters of any retrieved memory
appear verbatim in one of LongMemEval's evidence turns. With `expand`, memories carry neighbouring text, so a few no
longer start with an evidence turn's own words; the check may undercount F slightly. Scroll 2 costs more per query
than Tablet 2 because its output rate is higher ($6 against $3 per million tokens) and its rows are longer.

### What changed

- **`expand: true` traded count for length.** F's user lane held 22.3 memories a question against 46.8 without
  `expand`; the assistant lane was unchanged (18.5). Each memory was longer, and the total context shrank. The reader
  answered the same share of questions.
- **It helped abstention a little and cross-session questions not at all.** F declined 2 more of the 30 unanswerable
  questions than round 8d's `verify: 3` (80.0 against 73.3, CI 0.0 to +16.7), while multi-session and temporal dipped
  by 3.0 and 2.3 points, inside the error bars.
- **Scroll 2 hands back fewer, longer rows.** G returned 15.9 rows a question against Tablet 2's 25.9, after folding
  duplicates, at about a third of the latency. Its score is level with Tablet 2's default search and below F; the
  vendor's Scroll 2 report measures it on BEAM, not LongMemEval, so there is no published LongMemEval figure to
  compare with.
- **Any WOS arm right:** across round 8d's three arms and this round's three, 95.8% of questions were answered
  correctly by at least one, against the vendor's 95.7%. As in round 8d, that picks the best arm per question after
  grading, so it is an upper bound, not a score.

## Credit and run log

| Item | Amount |
|---|---:|
| Balance at the start of this round | $116.08 |
| Preflight (`/stats` on 500 stores, usage reads) and a two-call shape probe | $0.06 |
| Retrieval: F $3.11, G $2.99, G2 $4.42 (10-question pilots included) | $10.53 |
| Store deletion and its before/after `/stats` checks | $0.30 |
| **Used this round** | **$10.89** |
| Balance left on the account | $105.19 |
| Paid by us | $0.00 |

Reading and judging ran on subscriptions (1,500 Haiku reads, 1,500 `gpt-6.1-sol` grades, zero errors), $0.

## Privacy check

Round 8d's check, unchanged except that `expand: true` is an allowed request key, was run over the whole request log
after the stores were deleted and nothing was writing. The log now holds 261,177 requests, 6,050 of them from
this round (3,995 `/memory/stats`, 1,002 `/memory/search`, 500 `/memory/recall`, 533 `DELETE /memory/collection` and
20 usage reads). Every `query` equals a LongMemEval-S question, the only store ids are `r8d-qNNN`, and this
round stored nothing. The privacy pattern matched only inside verbatim LongMemEval-S text, as in round 8d.
Result: **clean: 0 unexplained matches and 0 fields outside the expected request keys**.

## Store deletion

After scoring, all 500 stores were deleted again with `DELETE /memory/collection`, and each was then checked with
`/memory/stats`. Deleting was much slower than in round 8d: a delete took 30 to 90 seconds instead of about 6, and
many answered HTTP 502 "The memory engine did not confirm the deletion ... Retry the same call to finish: repeating it
is safe." Stores that got the 502 already showed 0 memories, so the engine was deleting behind the timeout. The first
run retried each store up to 8 times in a row and had deleted 19 stores when it stalled, so we stopped it and switched
to passes: `/memory/stats` on every store, then one delete attempt per store still listed, then wait 5 minutes and
repeat. Pass 1 deleted 460 of 481 (21 answered 502), pass 2 deleted the remaining 21, and pass 3 found none listed.
The final check returned 404 for all 500 stores (receipt `DELETE_ALL_20261214T054102Z.json`). In all, 605 delete
attempts: 500 answered 200 and 105 answered 502. The account itself was not deleted. The vendor also said it would
delete the
restored stores on its side once told the run is finished; telling it is left to the owner.

## Caveats

- **One run per arm.** F against round 8d's `verify: 3` is within run-to-run noise. A second sample of each would be
  needed to call a difference of a point or two.
- **Different reader and judge from the vendor,** as in round 8d. The vendor's 95.7% is a mean of three runs with an
  Opus 5 reader that re-asks, judged by gpt-4o.
- **Round 8d's arms are reused, not re-read.** F, G and G2 were read and judged on 2026-12-13/14; round 8d's arms on
  2026-12-13. Same reader, prompt and judge, but a model behind a subscription can drift between days.
- **Scroll 2 at API defaults only.** The SDK's `S-2` presets, working memory (`/work/*`), rooms and sleep were not
  used. Those need a time zone or speaker setup on the store, or a reader that drives the tools.
- **Public benchmark only,** as in round 8d.

## Files

- [`round8e_scorecard.json`](round8e_scorecard.json): every arm, per-type paired differences against the vault and
  against round 8d's matching arm, preflight, retrieval costs, credit, privacy check and deletion receipt summary.
- [`round8e_grades_by_question.json`](round8e_grades_by_question.json): the judge's verdict per question for F, G, G2
  and round 8d's arms and vault control.
- [`bakeoff/round8e/`](../bakeoff/round8e/): the scripts as run (preflight, probe, retrieval/read/judge, score, privacy
  check, deletion). They import round 8d's modules from `bakeoff/round8d/` unchanged. Local paths and the privacy
  pattern come from environment variables.
