# Round 11 design (pre-registered before any scoring)

**Question.** Does yantrikdb-hermes-plugin 0.36.0 fix what round 4 found (recall tool 40.5 / 43.2, auto-recall 0.0)?
The vendor (u/yantrikdb, Reddit, 2026-12-15) says automatic recall now works from the first turn, that
`YANTRIKDB_CAPTURE=conversation` lets it recall what the assistant said, and that on this repo's replay harness over
100 public LongMemEval questions it "finds the evidence for 94 against the vault's 85". That claim is unverified here.

**Install.** Public PyPI release only, into the round's sandbox: `yantrikdb_hermes_plugin-0.36.0-py3-none-any.whl`
(sha256 `46ba84b71e45a20724643d10bf72a286bd5116a6abb90fe7e01312671b630063`, equal to PyPI's), default extras (no
`[rerank]`), engine `yantrikdb 0.30.0` (the newest the plugin admits, `<0.31.0`), bundled embedder, embedded mode.
Hermes source: a copy of the local checkout at `3158e077`. Plugin copied into each sandbox `HERMES_HOME/plugins/yantrikdb`.
Vendor code is read as data only; no plugin code is changed.

**Privacy.** All plugin processes (ingest, capture) run under `sandbox-exec` with loopback-only network and writes
limited to the round directory. Positive control before any private data: `curl` to pypi.org (DNS) and to
140.82.112.3:443 both fail inside the sandbox with kernel `deny network-outbound` records; a write outside the round
directory fails. Private contexts and answers never leave the machine and are not committed.

**Cost.** $0: Haiku over the Claude subscription through the round proxy (127.0.0.1:8911), gpt-6.1-sol over the
ChatGPT plan (round 6 `gpt_judge.py`). Quota is probed with zero-inference `get_usage`; new LLM calls stop at 75%
weekly use.

## Step 1: private set (round 4/6 harness)

* Corpus and questions: round 6's frozen corpus (375 episodes, 321 replay items) and the 42 frozen questions
  P01-P10, D01-D07, K01-K13, C01-C07, A01-A05 (`$R6/corpus/questions_frozen.json`; the 20 N questions are not part of
  this set).
* Ingest: `bakeoff/replay.py ingest` (unchanged), one store per capture level, notes via `on_memory_write`.
* Arms (fixed):
  * **A vault**, same-run control: round 6's stored vault contexts (`$R6/data/ctx/vault@pad.jsonl`), re-read and
    re-judged now.
  * **B auto-recall, default capture** (`capture=user`): the block `prefetch_all(q)` returns after
    `on_turn_start(1, q)` (`replay.py ask`).
  * **C auto-recall, `YANTRIKDB_CAPTURE=conversation`** (set in the sandbox `HERMES_HOME/.env`, which the harness
    loads): same block.
  * **D recall tool**: `yantrikdb_recall {"query": q}` result alone, default arguments, default-capture store. (Round
    4's recall-tool arm was block + tool with an empty block; with the block now about 8,000 characters, block + tool
    cut at 8,000 would be the block again, so the tool is read alone.)
* Context cut: first 8,000 characters (round 4 and round 6 `@8k`).
* Reader: `bakeoff.common.reader` (READER_SYSTEM, unchanged), Haiku, **n = 5** independent reads per (arm, question).
* Judge 1: `bakeoff.judge.grade` (Haiku, unchanged) on every answer. Judge 2: gpt-6.1-sol with the same judge prompt
  (round 6 `scripts/gpt_judge.py`), once per unique (question, answer).
* Score: points (correct 1, partial 0.5, else 0) over the 37 answerable questions x 100; abstain questions scored
  separately (correct_abstain). Per-question mean over the 5 runs, then mean over questions.
* Categories reported: answerable, **identifier** (18 questions whose gold answer contains a PR/issue number, commit
  hash, task/AMI/other ID or version: P08 D01 D02 K01 K02 K03 K04 K05 K06 K07 K08 K10 K11 K12 C01 C02 C03 C06,
  chosen by the regex below over the frozen gold answers, before scoring), non-identifier answerable (19), policy,
  decision, kanban, changed, abstain.
  `#\d{2,}|\bPR\s*#?\d+|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|\bt_[0-9a-f]{6,}\b|\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z][A-Za-z0-9_-]*-[A-Za-z0-9_-]*\d[A-Za-z0-9_-]*\b|\bv?\d+\.\d+\.\d+\b`
* Statistics: bootstrap over questions, 10,000 resamples, **seed 6**; paired bootstrap of B, C, D minus A on the same
  questions; under both judges.
* **LME arm selection:** the arm among B, C, D with the highest Haiku-judge answerable score; ties broken by the GPT
  judge score, then B before C before D.

## Step 2: public LongMemEval-S, all 500 questions

* Data: official `longmemeval_s_cleaned.json` (round 6 copy).
* Replay per question, fresh `HERMES_HOME` and store, in the sandbox (`bakeoff/round11/lme.py one`): each haystack
  session in haystack order is one Hermes session (`s000`...); per exchange (a user message plus the assistant
  messages after it; leading assistant messages form an exchange with an empty user message) `on_turn_start` +
  `sync_all` + flush + drain; then `on_session_end` and `shutdown_all`. Every message text gets its session date as a
  prefix, `[2023/05/30 (Tue) 11:27] ` (the private corpus carries the same kind of prefix; the plugin itself stamps
  wall-clock time, so without it the reader could not date anything). The question is turn 1 of a new session:
  `on_turn_start(1, q)`, `prefetch_all(q)`; the recall tool is called with `{"query": q}`.
* Both capture levels are captured (LLM-free) so the evidence check covers B, C and D; **only the selected arm is read
  and judged.**
* Reader: round 6 / round 8d official CoT `READER_T`, Haiku, max_tokens 1500, context cut at 33,000 characters,
  `Current Date` = question date. One read per question (round 8d).
* Vault: same-run control, round 6's stored vault contexts re-read now with the same reader (round 8d's vault
  control scored 78.0 under gpt-6.1-sol).
* Judges: LongMemEval's official `get_anscheck_prompt`, on Haiku and on gpt-6.1-sol.
* Statistics: accuracy over 500 with bootstrap CI; paired bootstrap (seed 6, 10,000) of the arm minus vault; per
  question type.
* **Evidence-hit rate (LLM-free),** on the 470 non-abstention questions, in the exact context handed to the reader
  (after the 33,000 cut), for vault, B, C and D. A gold message counts as present if any of its non-overlapping
  60-character windows (or the whole message, if shorter), whitespace- and case-normalised, occurs in the
  normalised context. Reported: `turn_any` / `turn_all` over the messages LongMemEval marks `has_answer`, and
  `session_any` / `session_all` over the answer sessions (a session is present if any of its messages is). Paired
  wins/losses vs vault with an exact two-sided sign test.
* The vendor's 100-question subset: reproduced only if it can be identified from public material; otherwise reported
  as not reproducible (it is not the first 100 questions: those contain no single-session-assistant questions; the
  vendor's 100 contained 12).

## Not done

No vendor contact. No changes to the live Hermes setup. No follow-up trial cards (recommendations only).
