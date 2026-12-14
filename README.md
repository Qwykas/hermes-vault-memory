# hermes-vault-memory

A memory bake-off for the [Hermes agent](https://github.com/NousResearch/hermes-agent), and the plugin that came
out of it.

**Where things stand (after round 10b, December 2026):**

- **On the owner's own history, nothing beat a plain folder of notes, but the best systems tied it.** The folder is
  one Markdown note per session, searched with a local full-text index (SQLite FTS5/BM25). Across the rounds on that
  history and about 23 systems, no system scored significantly above it in the same round. At an equal 33,000-character context budget it scored
  77%, with MemBukkit and Holographic's fact tool at 73% and four more systems within the error bars (about ±11
  points). Treat the top group as a tie, not a ranking.
- **It costs $0, runs no server and answers in milliseconds.** It stores no AI-written summaries, so it never
  loses an exact ID, and storing uses zero LLM calls. Brutha ([6c](report/ROUND6C.md), [8b](report/ROUND8B.md)) and nyx as
  shipped ([8](report/ROUND8.md)) also store with zero LLM calls. Mnemoteca spent 971 Haiku calls building its
  store for the same history.
- **Its weak spot is reworded questions.** On 20 new questions that share no wording with the notes, every system
  scored 30–58%. The vault scored 47% overall and 30% on the paraphrased half. Hindsight's own `reflect` answer
  did best there, at 65%. Keyword search needs the words to match.
- **Its other weak spot is facts that changed.** At about 54× the history, its score on changed-fact questions fell
  from 93% to 64%, though it held its overall score and stayed at about 22 ms per search. Rounds 10 and 10b tried
  three fixes suggested by commenters on LongMemEval-S's 78 changed-fact questions. None beat plain notes (92.8%): a
  narrow current-value table and keyword routing had no effect, and a table written at decision time hurt (82.1%).
- **Memory changes what the agent does, not just what it recalls.** In round 7, with no memory the agent got 42%
  of 24 decision questions right: applying past corrections, following the instruction that replaced an old one,
  and handling contradictions. Every round 7 memory system scored 73–96%. All of them are clearly above no memory, and
  they tie with each other at this sample size. A memory that never stores the conversation does not help: in
  round 8, mdvault fed only through its Hermes hooks scored 42%, the same as no memory.
- **A profile on top of search added nothing measurable.** In round 9, Honcho + vault and Brutha's Character
  primer + `memory_search` each tied the vault alone, on recall, decisions and new profile questions. After a
  one-week live trial, the owner turned Honcho off and now runs the vault alone. See
  [the live setup](#the-live-setup-vault-only-since-2026-12-14).
- **Deleting is leakier than it looks.** No deleted fact came back in an answer, but most systems leave the text on
  disk until a vacuum. Deleting a vault note does not remove it from Hermes's own session database, so
  `session_search` can still find it (see [privacy note](#privacy-note)).
- **On a public benchmark, a paid hosted memory API beat it.** On LongMemEval-S (all 500 questions, Haiku reader)
  the vault approach scored 79.0%, Hermes's `session_search` 78.2%, ripgrep 73.2% and agentsview 71.2%. But Wontopos WOS Tablet 2 scored 91.0% with the same reader and judge, against the vault's 78.0% in
  the same run, on vendor-provided credit ([8d](report/ROUND8D.md)). Sending the vendor's `expand: true` did
  not change that (90.4%, [8e](report/ROUND8E.md)). WOS was not run on the owner's private history, which would
  mean sending it to a hosted service. The vault still costs nothing and keeps everything on the machine.

One user, one month of real agent work. Each report lists its caveats.

### Best result per system

The highest score each system reached on the 42 original questions, with the same Haiku reader and judge as the
vault. Most rows come from round 6's equal-context test, where every system's search results were cut or padded
to 33,000 characters. That is the fairest comparison, because it removes "the vault wins because it reads more".

| System | Best score | Arm | Round |
|---|---|---|---|
| Brutha Solo v1.0.3 | 80% | one `memory_save` per turn, `memory_search` hits only, 33k context (same-run vault: 80%) | [8b](report/ROUND8B.md) |
| Markdown vault + SQLite FTS5/BM25 | 77% | 33k context | [6](report/ROUND6.md) |
| mdvault | 74% | on a Markdown folder: search, then read the top notes; 33k context | [8](report/ROUND8.md) |
| ReMe 0.4.2.3 | 73% | official Hermes plugin plus the old notes added through its own `auto_memory`, 33k context (same-run vault: 82%); plugin alone 65% | [8c](report/ROUND8C.md) |
| Hindsight (`reflect`, Haiku, fully consolidated) | 73% | own answer | [3](report/ROUND3.md) |
| MemBukkit | 73% | `memory_search`, largest top_k that fits | [6](report/ROUND6.md) |
| Holographic | 73% | `fact_store` tool | [6](report/ROUND6.md) |
| agentsview | 70% | 33k context | [6](report/ROUND6.md) |
| Hermes built-in `session_search` | 69% | 33k context | [6](report/ROUND6.md) |
| Uteke | 69% | `uteke_recall` tool | [6](report/ROUND6.md) |
| Hindsight (local Gemma 3 12B, fully consolidated) | 61% | all fact types, auto-recall | [6d](report/ROUND6D.md) |
| Plain .md + ripgrep | 64% | 33k context | [6](report/ROUND6.md) |
| Memanto | 58% | own answer | [3](report/ROUND3.md) |
| agentmemory | 53% | its tools | [4](report/ROUND4.md) |
| Mnemoteca | 53% | agent chooses what to save | [3](report/ROUND3.md) |
| OpenViking | 53% | `viking_search` | [3](report/ROUND3.md) |
| Mnemosyne | 51% | configured, + tool | [3](report/ROUND3.md) |
| Honcho | 47% | `honcho_search` | [3](report/ROUND3.md) |
| YantrikDB | 43% | recall tool, newer engine | [4](report/ROUND4.md) |
| Mem0 | 39% | `mem0_search` | [3](report/ROUND3.md) |
| nyx | 38% | as shipped, prefetch; recall stays under 16k characters | [8](report/ROUND8.md) |
| claude-mem | 24–28% | – | [4](report/ROUND4.md) |
| ByteRover | 19% | `brv_query` | [3](report/ROUND3.md) |
| Limbic | 18% | + tool | [3](report/ROUND3.md) |
| No memory | 0% | – | [3](report/ROUND3.md) |

Brutha v1.0.3's 80% is a tie, not a win: the vault scored the same 80% in that run (paired difference 0.0, CI -12.2
to +12.2), and the GPT judge put Brutha at 77% and the vault at 84%. Its round 6c arm (v1.0.2) scored 68%.
Rows from round 3 to 5 used each system's own context size, not the 33k cut. Every system refused all 5 trick
questions except Brutha at 8,000 characters (4 of 5) and Hindsight's `reflect` on local models (3 of 5). Many systems score far lower on their defaults: Hindsight
and Honcho auto-recall injected nothing on a new chat's first turn, Holographic stored almost nothing from a
replay, and Mnemosyne only recalls within the current session. The round reports give the default scores.

**Hindsight on local models was re-run to full consolidation.** The first run ([round 6d](report/ROUND6D.md))
asked its questions before consolidation finished. In the rerun every bank was drained first, and the arms landed at
42–61%, below the vault's 73% in that round. Its best partial-run number (65%) fell to 54% once consolidated.

### The live setup: vault only since 2026-12-14

From 2026-12-07 the repo owner ran Honcho (local, self-hosted) as the Hermes memory provider plus this plugin. The
idea was that they do different jobs: Honcho injects a profile of the user on every turn, and the vault finds exact
past details (PR numbers, commands, decisions) when the agent searches.

After one week the owner turned Honcho off and kept the vault alone, with Hermes's built-in memory. The one-week
check, on the live setup with the same Haiku reader:

- **On 20 questions about that week's real work,** the vault scored 80% and Honcho 50%.
- **On the 42 original questions,** they tied (vault 57%, Honcho 56%), both well below the bake-off because the live
  folder held about 2,100 notes, not the clean bake-off corpus.
- **Speed and reliability.** Recall took 0.055 s for the vault and 0.32 s for Honcho. Honcho's local server was down
  for about 37 hours during the week, and its background processing caused nearly all of the week's rate-limit
  errors on the subscription. The vault had no errors.

Honcho's data was kept, so the change is reversible. The results below are from before the switch.

[Round 9](report/ROUND9.md) tested the pairing as a unit, against Brutha's Character primer plus its
`memory_search`. **The pair did not beat the vault alone.** Honcho + vault scored 63.6 on round 6's questions, 85.4
on round 7's decisions and 83.3 on 15 new profile questions. The vault alone scored 62.7, 87.5 and 83.3, and the
Brutha pair 60.0, 87.5 and 66.7. Every pair-against-vault difference is inside the error bars under both judges.
Honcho alone scored 10.0, 47.9 and 13.3 (no memory: 0.0, 41.7 and 0.0).

At the live config (`contextTokens: 2000`) Honcho's injected block is about 8,000 characters of its user
representation, and the plugin's cut removes the peer card in every chat. Raising `contextTokens` to 8000 delivered
the card and did not raise any score. On these tests the vault carries the pairing; Honcho adds about 8,000
characters and 0.14 s per turn without a measured gain. A profile may still matter in long chats, which this round
did not test. Those numbers are from Honcho plugin 1.2.0; 1.3.0 injects a smaller block (about 2,300 characters).

### The rounds

- **Round 1** ([REPORT.md](REPORT.md)) and **round 2** ([report/ROUND2.md](report/ROUND2.md)): first comparison,
  then the systems readers suggested.
- **Round 3** ([report/ROUND3.md](report/ROUND3.md)) answers two criticisms: every chat was replayed turn by turn
  through each system's real Hermes plugin hooks, and every system finished its background processing before any
  question was asked (Hindsight at 100% consolidated, not 6%). Vault 78%, Hindsight `reflect` 73%.
- **Round 4** ([report/ROUND4.md](report/ROUND4.md)) adds agentsview, agentmemory, claude-mem, graphify,
  YantrikDB and tuned OpenViking, plus a scale test. With the history grown to about 54×, the vault, ripgrep and
  agentsview held their overall scores. The vault stayed at 22 ms per search, but ripgrep slowed from 0.19 s to
  7.2 s, and the vault's changed-fact score fell from 93% to 64%. graphify stacked on the vault tied it (70%);
  graphify alone scored 12%.
- **Round 5** ([report/ROUND5.md](report/ROUND5.md)) adds Holographic (Hermes's former built-in provider), Uteke
  and Brutha Solo. Nothing beat the vault (78%). Brutha came closest at 72%, on imported markdown with its tool
  reply trimmed to the hits. Holographic stored almost nothing on defaults (0%) and reached 65% when every turn
  went through its own tool. Uteke scored 60%, then 24% once 10× filler was added.
- **Round 5b** ([report/ROUND5B.md](report/ROUND5B.md)) adds MemBukkit, which round 5 missed. Tuned, it tied the
  vault at 73% in the same sandbox. Its own `memory_ask` answer scored 68%, and 6 of 7 on changed facts.
- **Round 6** ([report/ROUND6.md](report/ROUND6.md)) tests the critics' points: equal context budgets, 20 new
  frozen questions, a second judge (GPT agreed with Haiku on 77% of labels, κ 0.71, and kept the rankings), real
  error bars and LongMemEval-S. Dated "current decision" notes did not fix changed facts, because search rarely
  picked them.
- **Round 6b** ([report/ROUND6B.md](report/ROUND6B.md)) asks whether the same history as an
  [OKF](https://github.com/open-knowledge-format/open-knowledge-format) bundle beats plain markdown. Wrapping the
  notes in OKF changed nothing (65.5% vs 64.5%). A Haiku-written concept wiki scored 60% and lost exact details.
  Navigating from `index.md` instead of searching scored 19–32%.
- **Round 6c** ([report/ROUND6C.md](report/ROUND6C.md)) adds Brutha to round 6, which had left it out by mistake:
  62% at 8,000 characters and 68% at 33,000, inside the vault's error bars.
- **Round 6d** ([report/ROUND6D.md](report/ROUND6D.md)) runs Hindsight on local models (Gemma 3 12B and Gemma 4
  E2B on llama.cpp) on rented GPUs in the repo owner's own AWS account. The first run asked its questions before
  consolidation finished, so it was rerun with every bank drained. Fully consolidated, the best arm scored 61%
  (Gemma 3 12B, auto-recall), and `reflect` scored 51% and 42% with 2 made-up answers each, against 73% on Haiku and
  the same-round vault's 73%. Consolidating a month of history took 11 to 33 GPU hours. Both runs cost about $111 of
  GPU time.
- **Round 7** ([report/ROUND7.md](report/ROUND7.md)) tests applying memory: corrections carried to new
  situations, superseded instructions, contradictions and deliberate forgetting. The scenarios were hashed before
  any run. No memory 42%, every system 73–96%. Misses came from retrieval, or from the answer stating the right
  rule and then acting against it, almost never from storage. Mnemoteca in its intended agent mode scored 88%.
- **Round 8** ([report/ROUND8.md](report/ROUND8.md)) adds two plugin-catalog providers, mdvault and nyx, through the
  round 6 and 7 harnesses. mdvault fed only through its Hermes hooks scored 1% (it has no per-turn hook, so no
  conversation reached it). Pointed at a Markdown folder and reading the top hits in full, it reached 74% against the
  vault's 80% in the same run, inside the error bars, and 96% on round 7's decisions. nyx as shipped scored 30–38%:
  its search returns 200 characters per hit. Its opt-in Haiku extraction (2,122 calls) did not change that. nyx's
  `nyx_forget` only quarantines, leaving the text on disk; its owner-only purge removed every byte.
- **Round 8b** ([report/ROUND8B.md](report/ROUND8B.md)) runs Brutha v1.0.3, which round 8 should have
  included and did not. The vendor's fixes are visible: results come first, the per-turn reply shrank from 132k to
  48k characters, the first answer after a start takes 1.4 to 3.0 s instead of over 100 s, and hard delete leaves no
  bytes in the database or its WAL. Round 6c's arm did not move (63.5 at 8k and 68.9 at 33k, against 62 and 68).
  The per-turn arm, hits only, tied the vault at 33k (79.7 each; GPT judge 77.0 against 83.8). Round 7 decisions:
  91.7 native and 93.8 at 33k, against v1.0.2's 89.6 and 95.8.
- **Round 8c** ([report/ROUND8C.md](report/ROUND8C.md)) adds ReMe 0.4.2.3 (AgentScope), suggested by a commenter,
  through its official Hermes plugin. Its automatic recall scored 64.9 at its defaults and 55.4 / 60.8 at 8k / 33k,
  against the same-run vault's 77.0 and 78.4 / 82.4 (all below the vault beyond the error bars). The plugin has no
  `on_memory_write`, so Hermes' memory-tool notes never reach it; adding them through ReMe's own API lifted it to
  73.0 at 33k. Round 7 decisions: 93.8 native and 87.5 at 33k, tying the vault (89.6 and 83.3). Deleting a note file
  left each fact in a day index line that recall still returned; removing those lines cleaned recall, but the text
  stays in ReMe's session and agent logs. 7,964 Haiku calls ($12.12 API-equivalent).
- **Round 8d** ([report/ROUND8D.md](report/ROUND8D.md)) runs Wontopos WOS, a paid hosted memory API, on all 500
  LongMemEval-S questions with round 6's Haiku reader and judge. The run was paid with vendor-provided credit (a
  $300 grant plus a $100 top-up); we paid nothing, and only public LongMemEval-S text was sent. Tablet 2 with
  `verify: 3` scored 91.0% (without `expand: true`, so not the vendor's full published setting; corrected
  2026-12-13), against the same-run vault's 78.0% (paired +13.0, CI
  +9.2 to +16.8). Search and recall at defaults scored 86.2% and 82.8%. The gain is in multi-session (+29.3) and
  temporal (+18.0) questions. The vendor's 95.7% used Claude Opus 5 as the reader and gpt-4o as the judge. WOS never
  saw the 42-question corpus, so it is not in the table above. All 500 stores were deleted after scoring.
- **Round 8e** ([report/ROUND8E.md](report/ROUND8E.md)) reruns WOS on the round 8d stores after the vendor restored
  them from backup, with the two settings the vendor named afterwards. Search with `verify: 3` and `expand: true`
  (the vendor's LongMemEval setting) scored 90.4%, a tie with round 8d's 91.0% without `expand` (paired -0.6, CI
  -2.6 to +1.6) and +12.4 over the vault (CI +8.8 to +16.0). Scroll 2 at defaults, reading the same Tablet 2
  memories, scored 87.6% (search) and 86.2% (recall). Same Haiku reader and judge, vendor-provided credit, public
  LongMemEval-S text only; the stores were deleted again after scoring.
- **Round 9** ([report/ROUND9.md](report/ROUND9.md)) tests two memory pairs, each a profile that is always present
  plus exact lookups: the live Honcho + vault setup, and Brutha v1.0.3's default Character loaded by its `primer`
  tool, with playbooks on demand, plus `memory_search`. Neither pair beat the vault alone (round 6: 63.6 and 60.0
  against 62.7; round 7: 85.4 and 87.5 against 87.5), and the pairs tie with each other. On 15 new profile
  questions, Brutha's Character alone (36.7) beat Honcho's injected profile alone (13.3), but the search halves
  answered most of them anyway. At the live config, Honcho's peer card is cut before it reaches the model. Character,
  playbooks and primer all worked in Brutha's free mode.
- **Round 10** ([report/ROUND10.md](report/ROUND10.md)) lays a derived current-value table over the unchanged notes
  and BM25 on LongMemEval-S knowledge-update questions. Control scored 92.8%. A narrow backfill had no effect (-2.6,
  CI -6.4 to +0.5), a simulated decision-time write hurt (-10.8) by crowding gold sessions out of the budget, and even
  a gold-built table gained only +1.8 (not significant).
- **Round 10b** ([report/ROUND10B.md](report/ROUND10B.md)) adds round 10's missed arm E: a keyword classifier routes
  current-state questions to the latest note per topic and leaves history questions on the control's retrieval, with
  0 LLM calls. It labelled only 15 of 78 knowledge-update questions as current-state and changed 6 contexts: no
  effect (-0.8, CI -2.1 to 0.0; guard unchanged).
- **Long-term shadow test** ([report/long-term-shadow/](report/long-term-shadow/)) has been running since
  2026-12-08. Five systems ingest each night's real sessions and are asked frozen weekly questions at 0, 1, 4
  and 12 weeks. It publishes numbers only, and one week of 10 questions swings about ±25 points, so read the trend.

**What it cost us: $0 in model fees.** The Claude Haiku calls (ingest, consolidation, recall, answering and judging)
ran through a Claude subscription, via the Claude Agent SDK runtime behind a small local proxy. The second judge ran
on a ChatGPT plan. Two exceptions: round 6d's local-model runs used about $111 of rented GPU time, and the WOS
rounds ran on vendor-provided credit. The dollar
column below is the **API-equivalent** cost: what you would pay if you are *not* on a subscription and call the
Anthropic API instead. The table is round 3's, the last round that measured cost and latency for every system. Systems added later are not in it. Of those, Brutha (local embeddings only) and nyx as shipped stored the history
with zero LLM calls, so their storing cost is $0 too.

| System (round 3, best arm) | Score | Made-up answers | Recall p50 | API-equivalent $/mo (no subscription) | Round 1 | Runs |
|---|---|---|---|---|---|---|
| Markdown vault + SQLite FTS5/BM25 | 78% | 0 | 3 ms | $0 | 76–78% | nothing |
| Hindsight (`reflect`, fully consolidated) | 73% | 0 | 43 s | $116–932 | 77% | daemon + Postgres |
| Hermes built-in `session_search` | 66–72% ¹ | 0 | 14–32 ms | $0 | 62–70% (r2) | nothing (built in) |
| vault-memory plugin (`vault_search` defaults) | 69% | 0 | 5 ms | $0 | – | plugin |
| Plain .md + ripgrep | 68% | 0 | 0.18 s | $0 | 70% | nothing |
| Memanto (own answer) | 58% | 0 | 4.1 s | $0 | 69% | 2 containers |
| Mnemoteca (agent chooses what to save) | 53% | 0 | 0.73 s | $11–87 | 62% (r2) | CLI + local model |
| OpenViking (+ `viking_search`) | 53% | 0 | 0.54 s | $12–93 | 37% (r2) | Python server |
| Mnemosyne (configured, + tool) | 51% ² | 0 | 0.11 s | $8–63 | 51% (r2) | plugin + local model |
| Honcho (+ `honcho_search`) | 47% ³ | 0 | 2.2 s | $18–147 | 77% | 5 containers |
| Mem0 (+ `mem0_search`) | 39% | 0 | 0.15 s | $13–103 | 60% | library |
| ByteRover (+ `brv_query`) | 19% | 0 | 2.5 s | $160–1,280 | 23% | Node daemon |
| Limbic (+ tool) | 18% | 0 | 0.78 s | $0 | 24% | plugin + models |
| No memory | 0% | 0 | – | $0 | 1% | – |

One user, 42 questions. The 95% interval on one score is about ±11 points (bootstrap, [round 6](report/ROUND6.md#item-5-real-error-bars)). Every row refused all 5 trick questions. See the caveats in each
report.

¹ 66% at the tool's defaults, 72% asking for 8 full sessions. Stored the way a real install stores it (Kanban
sessions hidden, no old memory notes), it scored 27%.
² 0% with its default config, which only recalls within the current session.
³ Honcho's out-of-the-box auto-recall injected nothing on the first turn of a new chat: the plugin waits 2 s and
the dialectic took 5.7 s. Hindsight's default auto-recall hit the same kind of cap (3 s), scoring 11%, or 55% with
`recall_sync: true`. Details are in ROUND3.md.

**About the cost column.** We paid $0 extra. Round 3 made 14,244 Haiku calls, which would have cost about $30 at
API list prices. Rounds 1 and 2 made about 5,100, about $14. All of them went through a Claude subscription using
the Claude Agent SDK runtime (the headless Claude Code CLI), exposed to the memory systems as an OpenAI- and
Anthropic-compatible endpoint on 127.0.0.1 ([`bakeoff/sdk_proxy.py`](bakeoff/sdk_proxy.py)).
- **What the $/mo figures mean.** They are what saving and consolidating would cost at Haiku API list prices
  *without* a subscription, at this user's volume: about 4M tokens a month of chat (the low end of each range) plus
  28M of Kanban work (the high end).
- **Prices used:** $0.10/M input, $0.20/M cache write, $0.01/M cache read and $0.50/M output, as billed in the
  Claude CLI's own cost report. Those costs match Claude Haiku 5.5's list prices exactly, so the
  CLI's `haiku` alias was running Haiku 5.5. Reports that name `claude-haiku-4-5` are quoting the model id the
  proxy advertises, not the model that answered. Haiku 4.5 lists at $1/M input and $5/M output, about 10× more.
- **$0 either way:** the vault, plain files, Memanto (except its own-answer feature), Limbic and no memory use no
  LLM to save.
- **Check your terms first.** If you route background work like this through your own subscription, check its
  terms and usage limits. A memory system's ingest can make thousands of calls a day.

## What's in the repo

| Path | What it is |
|---|---|
| [`REPORT.md`](REPORT.md) | Results, method, caveats and tradeoffs: plain files vs Obsidian, vault vs Honcho vs hybrid, summaries vs full sessions |
| [`report/`](report/) | Scrubbed questions and gold answers; every grade per system per question ID; [round 2](report/ROUND2.md), [round 3](report/ROUND3.md), [round 4](report/ROUND4.md), [round 5](report/ROUND5.md), [round 5b](report/ROUND5B.md), [round 6](report/ROUND6.md), [round 6b](report/ROUND6B.md), [round 6c](report/ROUND6C.md), [round 6d](report/ROUND6D.md), [round 7](report/ROUND7.md), [round 8](report/ROUND8.md), [round 8b](report/ROUND8B.md), [round 8c](report/ROUND8C.md), [round 8d](report/ROUND8D.md), [round 8e](report/ROUND8E.md), [round 9](report/ROUND9.md), [round 10](report/ROUND10.md) and [round 10b](report/ROUND10B.md) write-ups, grades and scorecards; [`long-term-shadow/`](report/long-term-shadow/) weekly numbers |
| `__init__.py`, `plugin.yaml`, [`vault_memory/`](vault_memory/), [`skills/`](skills/) | The **vault-memory** Hermes plugin |
| [`templates/cron/`](templates/cron/) | Optional nightly digest and morning brief prompts |
| [`bakeoff/`](bakeoff/) | The harness, to rerun the bake-off on your own history (with an offline sample mode) |

## The vault-memory plugin

The plugin does three things:
- **Exports sessions.** Each finished Hermes chat or Kanban session becomes one Markdown note in a folder you
  choose: `<vault>/Sessions/YYYY/MM/YYYY-MM-DD-<title>-<id>.md`, with front matter for date, source, title and
  session id. Before writing, it removes injected memory blocks (Honcho/provider `<memory-context>`, plugin
  context, system notes), base64 payloads, compaction summaries and anything that looks like a credential.
- **Searches the vault.** It adds a `vault_search` tool: SQLite FTS5 with BM25 ranking (porter stemming, titles
  weighted 4×) over that folder only. The index updates incrementally, reindexing only files whose mtime or size
  changed. Results are the best-matching window of each note, with its path, date and score.
- **Supplies the rest.** A `vault_activity` tool lists one day's sessions and outcomes, for digests. There is
  also a `vault-memory` skill that tells the agent to search before answering questions about past work, plus
  a `hermes vault-memory` CLI and two automation blueprints.

It uses no LLM and no network, and needs nothing but the Python standard library, so it costs $0 to run with
or without a subscription. It reads Hermes's `state.db` read-only.

**It is not a memory provider,** so it works alongside whichever provider you use: Honcho, Mem0, Hindsight,
the built-in memory, or none. The provider gives the agent ambient context every turn. The vault gives it exact
recall when it asks. In these tests the vault did the work on its own, so a provider is optional.

### Privacy note

Exporting sessions copies full transcripts into the vault folder. Deleting a note removes it from `vault_search`
but not from Hermes's own `state.db`, which `session_search` reads. To forget something, delete it in both places.
The scrubber removes things that look like credentials, but it can't catch everything, so don't sync `Sessions/`
anywhere you wouldn't keep the raw chats.

### Install

```bash
hermes plugins install roborick/hermes-vault-memory
hermes plugins enable vault-memory
hermes plugins config vault-memory        # optional: set the vault folder etc.
hermes vault-memory export --days 30      # optional: backfill the last 30 days
hermes vault-memory search "release checklist"
```

Restart Hermes (or start a new session) so the tools and skill load. After that, the plugin exports finished
sessions in the background every 15 minutes. You can turn that off with `auto_export: false` and run `hermes
vault-memory export` from cron or launchd instead.

### Configuration

Settings live under `plugins.entries.vault-memory.settings` in `config.yaml`. Each one can also be set with an
environment variable, `VAULT_MEMORY_<KEY>` in upper case.

| Key | Default | Meaning |
|---|---|---|
| `vault_path` | `vault` | Vault root (absolute, `~`, or relative to the Hermes home). Point it inside your Obsidian vault if you use one. |
| `sessions_folder` | `Sessions` | Folder in the vault for exported sessions |
| `exclude_sources` | `[cron, subagent, oneshot, tool]` | Session sources never exported (add `kanban` to skip worker sessions) |
| `exclude_globs` | `[]` | Vault-relative globs the index skips, e.g. `Private/*` |
| `extra_scrub_patterns` | `[]` | Extra regexes removed from transcripts before export |
| `quiet_minutes` | `10` | Idle time after which a session counts as finished (it is rewritten if it continues) |
| `export_window_days` | `2` | How far back each incremental export looks |
| `auto_export` / `auto_export_interval_minutes` | `true` / `15` | Background export from inside Hermes |
| `index_refresh_seconds` | `60` | How often `vault_search` checks for changed files |
| `timezone` | system local | IANA timezone for note dates and folders |
| `user_label` | `User` | How your turns are labelled in notes |
| `state_db` / `cache_dir` | `state.db` / `cache/vault-memory` | Relative to the Hermes home |

### Plain folder or Obsidian?

Either works, and the agent can't tell the difference. Obsidian adds a UI, phone sync and a graph for *you*.
If you sync the vault to a phone, consider leaving `Sessions/` out of Sync: it holds full transcripts.

### Nightly digest and morning brief (optional)

The `templates/cron/` prompts are also registered as blueprints (`/blueprint` → `vault-memory:nightly-digest`,
`vault-memory:morning-brief`). The digest is a short daily note that links to the raw sessions. It does not
replace them: the report found that summaries drop the exact IDs people ask about. These two jobs are the
only part that uses an LLM: they run on whatever model your Hermes cron jobs use, so they cost nothing extra
on a subscription and two short agent runs a day on a pay-as-you-go API.

### Development

```bash
uv venv && uv pip install pytest pyyaml ruff
.venv/bin/ruff check . && .venv/bin/pytest
```

CI runs the same commands on Python 3.11–3.13. The tests cover the scrubber, the indexer and search, the
exporter, plugin registration, and an offline end-to-end run of the bake-off harness on the sample corpus.

## Rerunning the bake-off

See [bakeoff/README.md](bakeoff/README.md). In short:
```bash
BAKEOFF_DRY_RUN=1 python -m bakeoff.build_corpus --sample   # offline plumbing check
python -m bakeoff.build_corpus --state-db ~/.hermes/state.db # your own history (keep it private)
python -m bakeoff.sdk_proxy   # optional: serve the LLM calls from your Claude subscription (check its terms)
```

## License

MIT. See [LICENSE](LICENSE).
