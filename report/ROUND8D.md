# Round 8d: Wontopos WOS (Tablet 2) on all 500 LongMemEval-S questions

> **Correction (2026-12-13).** On 2026-12-13 the vendor told us that two statements in the first version of this
> report were wrong:
>
> 1. **Context expansion is a request option, not engine-side.** It is `expand: true` on `/memory/search`, and the
>    vendor's LongMemEval runs had it on. Our `verify: 3` arm did not send `expand: true`. So the arm we called
>    "vendor settings" **did not reproduce the vendor's retrieval settings.** Its 91.0% is still a valid result for
>    what it measured, search with `verify: 3` and no expansion, and is now labelled that way.
> 2. **Scroll 2 does not need a second ingest.** The vendor said its docs were wrong on this: memories stored with
>    Tablet 2 can be used with Scroll 2 right away.
>
> No numbers changed. The scripts in `bakeoff/round8d/` are kept as run, so their comments still carry the old
> understanding.
>
> **Rerun done: [round 8e](ROUND8E.md).** The vendor restored the 500 stores from backup. With `verify: 3` and
> `expand: true` (the vendor's setting) WOS scored 90.4%, a tie with this report's 91.0% (paired -0.6, CI -2.6 to
> +1.6). Scroll 2 on the same Tablet 2 memories scored 87.6% (search) and 86.2% (recall) at defaults.

Wontopos contacted the repo owner on Reddit and said its hosted memory API, WOS, scores 95.7% on LongMemEval-S with
its Tablet 2 model. The vault approach scored 79.0% on the same benchmark in round 6 with a Haiku reader. This round
puts WOS Tablet 2 through round 6's LongMemEval-S setup, unchanged: same 500 questions, same Haiku reader prompt, same
judge prompt and judge model.

**Funding disclosure.** WOS is a paid service, and this round was paid for with credit from the vendor. Wontopos put a
**$300 grant** on the account, and later a **$100 top-up**, which the vendor confirmed came from them. That is $400 of
vendor-provided credit, plus the free plan's $3. We paid nothing. The vendor did not see any answers, grades or this report before
publication.

**Data.** WOS only ever received public LongMemEval-S text: the haystack turns and the questions. No real history, no
vault note, no session and none of the bake-off's own questions were sent. Every outbound request was logged before
it left the machine, and the log was checked (see [Privacy check](#privacy-check)). All 500 WOS stores were deleted
after scoring. The account was kept.

## Short version

- **WOS Tablet 2 beats the vault on LongMemEval-S, clearly.** With search and `verify: 3` (without `expand: true`, so
  not the vendor's full published retrieval setting; see the correction above), WOS scored **91.0%** against the same-run vault's **78.0%**. That is +13.0 points
  paired (95% CI +9.2 to +16.8), from 82 questions WOS got right and the vault missed against 17 the other way.
- **The default arms win too, by less.** Search at defaults scored **86.2%** (+8.2, CI +4.6 to +11.8). Recall at
  defaults scored **82.8%** (+4.8, CI +1.0 to +8.6).
- **The gain is all in the cross-session questions.** On multi-session questions WOS scored 85.0 against the vault's
  55.6 (+29.3, CI +20.3 to +38.3). On temporal reasoning it scored 91.0 against 72.9 (+18.0, CI +10.5 to +25.6). On
  single-session and knowledge-update questions the two tie. The vault was better on single-session-assistant (100.0
  against 94.6) and on abstention (83.3 against 73.3), though neither difference clears the error bars.
- **We did not reproduce 95.7%, and the setups explain the gap.** The vendor's number is the mean of three runs with
  **Claude Opus 5 at maximum effort** as the reader, a reader that decides when to re-ask, and **gpt-4o** as the judge.
  This round uses **Haiku** as the reader and `gpt-6.1-sol` as the judge, both held fixed for every system in the
  bake-off. Our run also did not send `expand: true`, which the vendor's runs used. The paper itself measures a 2.0-point reader effect between two frontier readers; Haiku against Opus 5 is
  a bigger step. 91.0 with Haiku is consistent with the vendor's claim, not a refutation of it.
- **WOS reads less and finds more.** Its search returned about 4,900 characters of context per question at defaults
  and 12,400 with `verify: 3`. The vault's reader got 33,000. The evidence turn was in WOS's context for 95.8% and
  99.0% of questions.
- **Cost.** Storing the benchmark (50.9M billed input tokens, 246,738 store calls) took most of the credit: the full
  run used **$284.08**. Retrieval for all 500 questions cost **$1.36** at search defaults, **$3.29** with `verify: 3`
  and **$1.30** for recall. Ingest is rate-limited to 150 requests a minute, so storing took more than 27 hours.

## Setup

**System.** WOS (https://wontopos.com), model Tablet 2, through its HTTP API with plain `urllib` (no vendor SDK, no
vendor code run). Scroll 2 was not tested. The first version of this report said Scroll 2 keeps separate memory
and would need a second full ingest, about $280 more. That came from the vendor's docs, and the vendor has since said
the docs were wrong: memories stored with Tablet 2 can be used with Scroll 2 right away (correction, 2026-12-13).

**Ingest.** One WOS store per question (`r8d-q001` to `r8d-q500`), filled from that question's own haystack. This
follows the vendor's own published ingest for its benchmark runs: one `/memory/store` call per turn in session order,
assistant turns tagged `speaker: "me"`, each turn tagged with its session date as `event_date`, content cut at 8,000
characters. Conversation ids were neutral indexes (`s000`...), because LongMemEval's session ids contain the word
"answer" and would leak the gold session. A store averaged about 7,000 memory records after ingest.

**Retrieval arms.** Each arm uses one call per question, with the question text as the query:

| Arm | Call | What it returns |
|---|---|---|
| search default | `/memory/search {user_id, query}` | Tablet 2 default: 20 results, no re-ask |
| search `verify: 3` | `/memory/search {user_id, query, verify: 3}` | up to 3 more engine passes; `verify_used` was 3 on every question |
| recall default | `/memory/recall {user_id, query}` | long-term memories, short-term turns and the turns around the top memory |
| vendor settings (not reproduced) | same request as search `verify: 3`; did not send `expand: true` | see below |

Search results come in two lanes, the user's (`memories`) and the assistant's (`self_memories`). The reader got both,
user lane first, in the engine's own order, one line per memory (`[date] speaker: text`), up to round 6's
33,000-character budget. No WOS arm came near it: the largest context was 21,521 characters.

**Vendor settings arm (not reproduced; corrected 2026-12-13).** We were asked to also run WOS at the settings the vendor used for its own LongMemEval run,
taken from its public repository (`wontopos/beam1m-tablet-2`, `lme/`) and the paper
([arXiv 2608.23920](https://arxiv.org/abs/2608.23920)), section 3.1. We read both as data and ran none of their code.
The published settings are 20 results per search, context expansion on, structural and duplicate filtering on, the
archival lane on, and a re-ask ceiling of 3. We treated expansion, filtering and the archival lane as engine-side
rather than request parameters, and 20 results is Tablet 2's default, so we sent the search `verify: 3` request for
this arm and shared that arm's retrievals, reads and grades rather than buying the same retrieval twice. **That was
wrong for expansion.** On 2026-12-13 the vendor told us that context expansion is a request option, `expand: true` on
`/memory/search`, and that its LongMemEval runs had it on. Our request did not send it, so this arm is search
`verify: 3` without expansion, not the vendor's retrieval settings. The 91.0% stands for what was measured. The rerun
with `expand: true` is [round 8e](ROUND8E.md): 90.4%, a tie.

Besides expansion, two things in the vendor's setup are not reproduced, and we say so rather than approximate them:

- **Reader-in-the-loop re-ask.** In the vendor's LongMemEval run, the paper says, the reader "read what came back and
  asked again when it judged the evidence insufficient, up to the same ceiling". Here the engine spends the re-ask
  budget on its own (`verify_used` was 3 on all 500 questions), and the reader reads once. Reproducing their loop
  means running their harness, which we did not do.
- **Reader prompt.** The paper's appendix A.3 has its own LongMemEval reader prompt. We used round 6's prompt for
  every system, so the comparison with the vault stays a comparison of retrieval.

**No hand tuning.** The vendor also told us that "the more you get used to the tool, the better memory performance you
can get". Every system in this bake-off was run at its documented or published best settings, not tuned by us
against the benchmark, and WOS was treated the same way. Nothing beyond the published settings above was tried.

**Reader and judge.** Identical to round 6's LongMemEval arm. Reader: Claude Haiku 5.5 on the Claude subscription,
through the local Agent SDK proxy, with round 6's step-by-step LongMemEval reader prompt and `max_tokens` 1500.
Judge: LongMemEval's official `get_anscheck_prompt` (per question type, with the abstention variant), run on
`gpt-6.1-sol` over the ChatGPT plan. No paid API was used for reading or judging. 1,500 reader calls for the three
WOS arms, zero errors; every arm has 500 reads and 500 grades.

**Vault control.** Round 6's stored vault contexts for the same 500 questions (33,000 characters each) were re-read and
re-judged in this round with the same reader and judge. The vault scored 78.0% here against 79.0% in round 6, which
is the reader and judge's run-to-run noise on identical contexts. Paired differences below use the same-run 78.0.

**Statistics.** Paired bootstrap over questions, 10,000 resamples, seed 6, same questions for both arms.

## Results

Accuracy by LongMemEval question type. The type counts include the 30 abstention questions, as the vendor's records
do. The last column is the vendor's published number, which used a different reader and judge (see above), so it is
a reference point, not a same-setup comparison.

| Type (n) | WOS search `verify: 3` (no `expand`; not vendor settings) | WOS search default | WOS recall default | Vault, same run | Vendor published (Opus 5 reader, gpt-4o judge) |
|---|---:|---:|---:|---:|---:|
| single-session-user (70) | 95.7 | **98.6** | 95.7 | 95.7 | 95.2 |
| single-session-assistant (56) | 94.6 | 96.4 | 98.2 | **100.0** | 98.8 |
| single-session-preference (30) | **93.3** | **93.3** | 83.3 | 83.3 | 100.0 |
| multi-session (133) | **85.0** | 75.9 | 69.9 | 55.6 | 93.0 |
| knowledge-update (78) | **93.6** | 91.0 | 88.5 | 91.0 | 94.9 |
| temporal-reasoning (133) | **91.0** | 81.2 | 78.9 | 72.9 | 97.0 |
| abstention (30, inside the rows above) | 73.3 | **86.7** | 73.3 | 83.3 | 90.0 |
| **All 500** | **91.0** | 86.2 | 82.8 | 78.0 | 95.7 |
| vs same-run vault (paired, 95% CI) | +13.0 (+9.2 to +16.8) | +8.2 (+4.6 to +11.8) | +4.8 (+1.0 to +8.6) | | |

For reference, the vault scored **79.0%** in round 6, and the vendor's 95.7% is the mean of three runs (95.2, 96.0,
96.0) from its published records.

Per type, `verify: 3` against the same-run vault (paired, 95% CI): multi-session +29.3 (+20.3 to +38.3), temporal
reasoning +18.0 (+10.5 to +25.6), single-session-preference +10.0 (-6.7 to +26.7), knowledge-update +2.6 (-3.8 to
+9.0), single-session-user 0.0 (-5.7 to +5.7), single-session-assistant -5.4 (-12.5 to 0.0).

Under round 6's convention (abstention questions counted separately, 470 in the type rows), `verify: 3` scores 96.9
single-session-user, 94.6 assistant, 93.3 preference, 87.6 multi-session, 95.8 knowledge-update and 90.6 temporal.
The vault's figures in this run are 95.3, 100.0, 83.3, 52.9, 94.4 and 71.7.

### Retrieval, latency and cost

| Arm | Context chars (mean) | Memories (mean) | Evidence in context | WOS latency p50 / p95 | WOS output tokens / query | Credit for 500 queries |
|---|---:|---:|---:|---:|---:|---:|
| search `verify: 3` | 12,405 | 65.4 | 99.0% | 1.44 s / 3.11 s | 2,132 | $3.29 |
| search default | 4,913 | 25.9 | 95.8% | 1.03 s / 2.46 s | 846 | $1.36 |
| recall default | 4,104 | 20.0 | 93.9% | 0.28 s / 0.91 s | 802 | $1.30 |
| vault (round 6 contexts) | 33,214 | | | | | $0 |

"Evidence in context" is a loose check: a question counts if the first 200 characters of any retrieved memory
appear verbatim inside one of LongMemEval's evidence turns. It is not the vendor's `gold_in_pool` measure. Latency is
the API round trip measured from this machine.

### What the misses look like

- **Re-ask costs some abstention and some single-session answers.** `verify: 3` widened the context on every
  question. On the 30 questions that should be declined it answered 8 wrongly against the default search's 4, and on
  single-session-user it scored 95.7 against 98.6. The vendor's paper reports the same single-session-user cost
  (4.2 points), because asking again adds material that competes with an answer already found.
- **Re-ask pays on cross-session questions.** `verify: 3` against search default: 38 questions gained, 14 lost. Of
  the 38 gains, 17 are multi-session and 15 temporal reasoning.
- **Any WOS arm right:** 94.4% of questions were answered correctly by at least one of the three arms, close to the
  vendor's number. That is an upper bound, not a score: it picks the best arm per question after grading.

## Credit and run log

| Item | Amount |
|---|---:|
| Free plan credit | $3.00 |
| Vendor grant | $300.00 |
| Vendor top-up (confirmed by the vendor 2026-12-12) | $100.00 |
| Pilot, 5 questions (before the grant) | $2.84 |
| Full run: ingest, retrieval, recovery reads, store deletes | $284.08 |
| Balance left on the account | $116.08 |
| Paid by us | $0.00 |

Most of the full run's cost is ingest: 50.9M billed input tokens at $5 per million plus a request fee per stored
turn. The full-run figure includes six stores that were filled, then deleted and filled again after a vendor
incident (below). Retrieval for the three arms together cost $5.95. Reading and judging cost $0: they ran on
subscriptions. The 1,500 Haiku reader calls would have cost $1.61 at API rates.

**Vendor incident during ingest.** At question 451 the WOS engine returned HTTP 502 on 36 store calls across stores
451 to 456, and the retries got HTTP 409 with "outcome unknown". The run stopped on the first failure. We did not
retry under new keys or score any partial store. The vendor fixed the engine, then checked those stores directly and
confirmed that all 36 writes had been rejected before anything was written. With the owner's approval we deleted
only those six stores and filled them again from scratch, then finished questions 457 to 500. All 500 stores were
complete, with no failed write, before any retrieval ran. The vendor said our run was what surfaced the bug.

**Pilot.** Before the grant, 5 questions were run on the free credit to measure the real cost per question ($0.556).
Those 5 stores were reused in the full run. The pilot itself is not a published result.

## Privacy check

Every request to WOS was appended to a local log before it was sent: method, path and full JSON body (the API key
travelled only in a header and was never logged). After the run and the store deletion, with nothing still writing, the whole log (255,127 requests) was
checked:

- every stored `content` field equals a LongMemEval-S turn (stripped and cut at 8,000 characters);
- every `query` equals a LongMemEval-S question;
- the only metadata keys are `event_date`, `conversation_id` and `speaker`, and the only store ids are `r8d-qNNN`;
- the privacy pattern (personal and organisation names, home paths, e-mail domains, internal hostnames) matched only
  inside verbatim public LongMemEval-S turns, such as a ShareGPT turn containing `C:/Users/...`.

Result: **clean**. No request carried anything that is not public LongMemEval-S data.

## Store deletion

After scoring, all 500 stores were deleted with `DELETE /memory/collection`, and each was then checked with
`/memory/stats`, which answered 404 (unknown store) for every one. Some deletes first returned HTTP 502 with
"did not confirm deletion, so nothing was removed" and were simply sent again; six needed a second pass. The account itself was not deleted.

## Caveats

- **Different reader and judge from the vendor.** The headline comparison with the vault holds the reader and judge
  fixed. The comparison with the vendor's 95.7% does not: Opus 5 at maximum effort is a much stronger reader than
  Haiku, and gpt-4o and `gpt-6.1-sol` are different judges.
- **One run per arm.** The vendor reports a run-to-run spread of 0.8 points. Our vault control moved 1.0 point between
  round 6 and this round on identical contexts.
- **Vendor settings were not reproduced.** Our `verify: 3` request did not send `expand: true`, which the vendor's
  LongMemEval runs used (correction, 2026-12-13). The reader-in-the-loop re-ask and the vendor's reader prompt were
  not reproduced either (see [Setup](#setup)). The rerun with `expand: true` and Scroll 2 is
  [round 8e](ROUND8E.md).
- **Public benchmark only.** WOS never saw the bake-off's own 42-question corpus, so it has no row in the README's
  42-question table. LongMemEval-S is synthetic chat history; this round says nothing about how WOS handles one
  person's real agent sessions.
- **Funding.** The run was paid with vendor-provided credit ($300 grant plus $100 top-up). The vendor did not see
  the results before publication.

## Files

- [`round8d_scorecard.json`](round8d_scorecard.json): every arm, per-type paired differences, retrieval costs, the
  vendor's published reference numbers and the credit accounting.
- [`round8d_grades_by_question.json`](round8d_grades_by_question.json): the judge's verdict per LongMemEval question
  ID for each WOS arm and the vault control.
- [`bakeoff/round8d/`](../bakeoff/round8d/): the scripts as run (ingest, retrieval, read, judge, score, privacy check,
  recovery and deletion). Local paths and the privacy pattern come from environment variables.
