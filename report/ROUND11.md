# Round 11: YantrikDB plugin 0.36.0 rerun

**Question.** The YantrikDB developer (u/yantrikdb on r/hermesagent, 2026-12-15) said plugin 0.36.0 fixes what
[round 4](ROUND4.md) found. In round 4 the recall tool scored 40.5 and 43.2, and automatic recall scored 0.0 because it
injected nothing usable. They said automatic recall now works from the first turn, that
`YANTRIKDB_CAPTURE=conversation` lets it recall what the assistant said, and that on this repo's replay harness over
100 public LongMemEval questions "it finds the evidence for 94 against the vault's 85". They asked us to look at
identifier-style questions in particular, which they said this release does not target.

**Answer.**

* **Automatic recall now works.** Round 4 scored 0.0. On the private set it now scores 29.5 (Haiku judge) and 31.1
  (GPT judge).
* **On the private set it still loses to the vault by about 40 to 50 points.** Every YantrikDB arm is far behind the
  vault under both judges, and every confidence interval excludes zero.
* **Identifier questions are where the gap is largest.** On the 18 questions whose answers are PR numbers, hashes, IDs
  or versions, the vault scored 66.7 (Haiku) / 87.2 (GPT). The best YantrikDB arm scored 23.9 / 25.6.
* **On public LongMemEval-S (500 questions) it ties the vault.** It scored 72.6 against 72.0 (Haiku judge, paired
  +0.6, CI -4.0 to +5.0) and 80.8 against 79.0 (GPT judge, +1.8, CI -2.2 to +5.8). It does this with a context of
  about 7,000 characters, against the vault's 33,000.
* **The 94-versus-85 evidence claim did not reproduce.** We could not identify the 100-question subset (see below). On
  all 470 answerable questions, measured in the exact context the reader saw, the vault had a gold answer turn present
  on 94.5%. The plugin's default arm had one on 86.2%. With `capture=conversation` the plugin had 92.8%, which is about
  the same as the vault (16 wins, 24 losses, p = 0.27). The vault's 85 does not match how this harness feeds the vault.

Pre-registration: [`bakeoff/round11/DESIGN.md`](../bakeoff/round11/DESIGN.md), commit `a2242213`, made before any
scoring. Scorecard: [`round11_scorecard.json`](round11_scorecard.json). Per-question LongMemEval grades and evidence
flags: [`round11_lme_grades_by_question.json`](round11_lme_grades_by_question.json). Private answers stay local; only
aggregates are published.

## Setup

* **Plugin.** `yantrikdb-hermes-plugin 0.36.0` from PyPI. The wheel's sha256 is `46ba84b7…0063`, the same as PyPI's.
  It was installed with default extras, so without `[rerank]`, and the recall tool reported `reranked: false`. The
  engine was `yantrikdb 0.30.0`, the newest the plugin accepts (`<0.31.0`); the developer measured on 0.29.0. It ran in
  embedded mode with the bundled embedder. Hermes was a copy of the local checkout at `3158e077`. The plugin went into
  each arm's sandbox `HERMES_HOME/plugins/yantrikdb`. No plugin code was changed.
* **Privacy.** Every plugin process ran under `sandbox-exec` with loopback-only network, and could write only inside
  the round directory. A positive control ran before any private data was used:
  * `curl` to pypi.org failed at DNS.
  * `curl` to 140.82.112.3:443 failed, with kernel `deny(1) network-outbound` records.
  * A write outside the round directory failed.
* **Cost.** $0. Haiku ran on the Claude subscription through the round's local proxy, and gpt-6.1-sol on the ChatGPT
  plan. Weekly subscription use went from 58.4% to 59.3%.

## Step 1: private set (42 questions, round 4/6 harness, n = 5)

The corpus is round 6's (375 episodes, 321 replay items), replayed through `bakeoff/replay.py`, unchanged. Every arm
was cut to 8,000 characters (round 4's cut) and given the same Haiku reader five times. The judges were
`bakeoff.judge` on Haiku and the same prompt on gpt-6.1-sol. Scores are points (correct 1, partial 0.5). Paired
bootstrap over questions, 10,000 resamples, seed 6.

* **A** is the vault, the same-run control: round 6's stored contexts, re-read and re-judged now.
* **B** is automatic recall, default capture (`capture=user`): the block that `prefetch` returns on turn 1.
* **C** is automatic recall with `YANTRIKDB_CAPTURE=conversation`.
* **D** is the recall tool (`yantrikdb_recall`, default arguments) on its own.

| Answerable (37) | Haiku judge | GPT judge | Paired vs vault, Haiku | Paired vs vault, GPT |
|---|---|---|---|---|
| A vault | **68.9** (59.5–78.1) | **80.5** (69.7–90.3) | – | – |
| B auto-recall, default | 29.5 (17.8–42.2) | 31.1 (18.4–45.1) | -39.5 (-52.2 to -26.8), 3 better / 22 worse | -49.5 (-64.6 to -34.9), 1 / 25 |
| C auto-recall, conversation | 27.3 (15.7–40.0) | 26.8 (14.3–40.8) | -41.6 (-55.1 to -28.1), 4 / 24 | -53.8 (-70.0 to -37.0), 3 / 26 |
| D recall tool | 24.1 (13.2–35.9) | 22.7 (11.6–35.4) | -44.9 (-57.8 to -32.2), 4 / 25 | -57.8 (-71.9 to -43.8), 2 / 28 |

| Category | n | A vault | B | C | D |
|---|---|---|---|---|---|
| **Identifier** (Haiku / GPT) | 18 | 66.7 / 87.2 | 17.8 / 22.2 | 23.9 / 25.6 | 13.9 / 16.1 |
| Non-identifier | 19 | 71.1 / 74.2 | 40.5 / 39.5 | 30.5 / 27.9 | 33.7 / 28.9 |
| Policy | 10 | 88.0 / 89.0 | 58.0 / 55.0 | 52.0 / 48.0 | 50.0 / 44.0 |
| Decision | 7 | 44.3 / 58.6 | 24.3 / 17.1 | 30.0 / 28.6 | 21.4 / 11.4 |
| Kanban | 13 | 70.0 / 82.3 | 13.1 / 21.5 | 13.8 / 16.2 | 9.2 / 14.6 |
| Changed facts | 7 | 64.3 / 87.1 | 24.3 / 28.6 | 14.3 / 14.3 | 17.1 / 18.6 |
| Abstain (refused) | 5 | 5/5 | 5/5 | 5/5 | 5/5 |

The identifier gap compared with the vault is -48.9 (B), -42.8 (C) and -52.8 (D) under the Haiku judge, and -65.0,
-61.7 and -71.1 under GPT. All CIs exclude zero. A check that uses no LLM gives the same picture: of 50 gold
identifier tokens, the vault's 8,000-character context contains 49, B's contains 11, C's 12 and D's 7. The five runs
varied by 1.8 to 2.7 points (SD), so five reads were enough.

**Post-hoc diagnostic (not pre-registered).** We re-read round 4's stored recall-tool contexts (engine 0.26.0, same
construction) now, as arm D4. They scored 34.6 (Haiku) / 33.5 (GPT). The 0.36.0 tool minus the round 4 tool was:

* answerable: -10.5 (CI -22.7 to +1.6) Haiku, -10.8 (-24.3 to +2.7) GPT;
* identifier questions: -18.9 (-37.2 to -2.2) Haiku, -17.8 (-40.0 to +3.9) GPT.

The 0.36.0 tool's top result differs from round 4's on 31 of 42 questions. Gold identifier tokens inside the
8,000-character cut fell from 18 to 7. Today's reader and judges score round 4's contexts below round 4's own 43.2,
so part of that old number was drift. On identifier questions the new release ranks worse than the old one.

Under the pre-registered rule, **B** (highest Haiku answerable score) went on to LongMemEval-S.

## Step 2: public LongMemEval-S, all 500 questions

Each question got a fresh sandbox `HERMES_HOME` and store. Each haystack session was replayed in order through the
real Hermes `MemoryManager`, with one `on_turn_start` and `sync_all` per exchange, then `on_session_end`. Each message
was prefixed with its session date, because the plugin stamps wall-clock time. The question was asked as turn 1 of a
new session. The reader was round 6/8d's official CoT prompt on Haiku, with a 33,000-character cut. The judges used
LongMemEval's own `get_anscheck_prompt` on Haiku and on gpt-6.1-sol. The vault is round 6's stored contexts, re-read
now.

| LongMemEval-S (500) | Haiku judge | GPT judge | Context chars (median) |
|---|---|---|---|
| Vault (same run) | 72.0 (68.0–75.8) | 79.0 (75.4–82.4) | 33,000 |
| YantrikDB B, auto-recall block | 72.6 (68.8–76.6) | 80.8 (77.4–84.2) | 7,064 |
| Paired B − vault | +0.6 (-4.0 to +5.0), 67 better / 64 worse | +1.8 (-2.2 to +5.8), 58 / 49 | |

The vault's 79.0 under GPT matches round 8d's 78.0 to within noise. Results by question type (GPT judge):

| Type | n | Vault | B |
|---|---|---|---|
| Multi-session | 133 | 55.6 | **76.7** |
| Temporal reasoning | 133 | 74.4 | **86.5** |
| Knowledge update | 78 | 93.6 | 91.0 |
| Single-session user | 70 | 97.1 | 98.6 |
| Single-session preference | 30 | 83.3 | 80.0 |
| Single-session assistant | 56 | **100.0** | 41.1 |

The tie hides two opposite effects. The plugin's short, ranked block helps on multi-session and temporal questions,
where the vault's 33,000-character context is crowded. Default capture stores no assistant turns, so it fails most
questions about what the assistant said. That is the gap `capture=conversation` exists to close.

**Evidence-hit rate (no LLM).** This was measured on the 470 non-abstention questions, in the exact context handed
to the reader (after the cut). A gold message counts as present if one of its 60-character windows appears in that
context. "Turn" means a message LongMemEval marks `has_answer`; "session" means any message from a gold session.

| Arm | Gold turn present (any) | All gold turns | Gold session present (any) | All gold sessions | Assistant questions: turn present | Paired turn-any vs vault |
|---|---|---|---|---|---|---|
| Vault | **94.5** | 78.1 | 95.5 | 81.5 | 100.0 | – |
| B block, default capture | 86.2 | 75.7 | 97.4 | 88.9 | 14.3 | 16 wins / 55 losses, p < 0.001 |
| C block, conversation capture | 92.8 | **82.3** | 97.9 | 89.1 | 69.6 | 16 / 24, p = 0.27 |
| D recall tool, default capture | 86.8 | 80.9 | **98.1** | **93.0** | 14.3 | 17 / 53, p < 0.001 |

C was captured, but under the pre-registered rule it was not read and judged. Its evidence rate puts its gold turn
present about as often as the vault does, and it adds most of the assistant turns that B misses (69.6% against 14.3%).

**The developer's 100-question subset.** We could not identify it:

* Their benchmark README and PRs #173, #178 and #184 give no question list or seed.
* It is not the first 100 questions. Those contain no single-session-assistant questions; their subset contained 12.

Over all 470 questions, the vault's gold turn was present 94.5% of the time in this harness, not 85%. The developer's
85 probably comes from a different vault setup or budget. Their 94 is close to our 92.8 for `capture=conversation`,
so on the full set the claim that YantrikDB beats the vault on evidence does not hold, but the claim that it is
competitive does.

## Caveats

* The private vault arm is round 6's stored contexts, so the same-run control repeats reading and judging, not
  retrieval. LongMemEval's vault is the same.
* LongMemEval used one read per question, as round 8d did. Private reads were n = 5.
* Engine 0.30.0, not the developer's 0.29.0, and no `[rerank]`. The developer's numbers may depend on either.
* The evidence check is a substring match. A context that paraphrases or summarises a gold turn counts as a miss. The
  plugin stores turns verbatim (with a date prefix), and the vault's 94.5% shows its contexts carry turns verbatim
  too, so the check treats both alike.
* The D4 diagnostic was added after scoring and is labelled as post-hoc.

## Recommendation (not acted on)

* **Keep the vault for this setup.** Its private-history lead is 40 to 50 points, and largest on identifiers.
* **For a public-style conversational workload, YantrikDB with `YANTRIKDB_CAPTURE=conversation` is worth a further
  look.** It matches the vault at a fifth of the context and does better on multi-session and temporal questions. Its
  full LongMemEval-S read is the missing arm.
* **For the developer:** identifier recall regressed against the round 4 release (post-hoc), and that is the private
  set's main weakness.
