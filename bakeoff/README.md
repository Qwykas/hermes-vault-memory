# Bake-off harness

This is the code that produced the numbers in [../REPORT.md](../REPORT.md). Use it to rerun the comparison on your
own Hermes history.

> **Privacy.** A corpus built from your history contains your real conversations. Keep `BAKEOFF_DIR` outside any
> repository you publish. The repo's `.gitignore` already ignores `bakeoff-run/`, `corpus/`, `data/` and `results/`.

## Quick check (offline, 10 seconds)

```bash
export BAKEOFF_DIR=/tmp/bakeoff-sample BAKEOFF_DRY_RUN=1
python -m bakeoff.build_corpus --sample          # 10 synthetic episodes + 8 questions
for s in nomem grep vault; do
  python -m bakeoff.run_baselines ingest $s && python -m bakeoff.run_baselines ask $s
done
python -m bakeoff.judge nomem grep vault && python -m bakeoff.analyze
```

`BAKEOFF_DRY_RUN=1` replaces the LLM reader and judge with keyword stubs, so the scores test the plumbing and
mean nothing. CI runs this.

## Optional local retriever: Fidelis

Install [`fidelis-memory==0.2.0`](https://pypi.org/project/fidelis-memory/0.2.0/) in a separate environment. Start
local Ollama with `nomic-embed-text` available. Give Fidelis a fresh, disposable directory for every ingest.
In one terminal, with the Fidelis environment active:

```bash
fidelis_dir=$(mktemp -d)
cd "$fidelis_dir"
cat > fidelis.json <<'EOF'
{"store_path":"store","ollama_url":"http://127.0.0.1:11434","embed_model":"nomic-embed-text"}
EOF
MEM0_DIR="$fidelis_dir/mem0" FIDELIS_QUEUE_DIR="$fidelis_dir/queue" \
  MEM0_TELEMETRY=False ANONYMIZED_TELEMETRY=False \
  fidelis-server --config "$fidelis_dir/fidelis.json" --port 8879
```

In a second terminal at the benchmark repository root, run the public synthetic check:

```bash
export BAKEOFF_DIR=$(mktemp -d) BAKEOFF_DRY_RUN=1
python -m bakeoff.build_corpus --sample
python -m bakeoff.adapters.fidelis ingest fidelis --url http://127.0.0.1:8879
python -m bakeoff.adapters.fidelis ask fidelis --url http://127.0.0.1:8879
python -m bakeoff.judge fidelis
```

Keep the same disposable Fidelis server and store running unchanged through `ask`, then stop the server. Use a
fresh `BAKEOFF_DIR` for each comparison. Each `ask` replaces any existing answer rows for the arm. The adapter
sends one verbatim
record per episode to Fidelis and gives the shared reader up to eight ranked records and 33,000 characters.
The retrieval path uses local embeddings. The harness still controls the reader and judge for scored runs.
An offline synthetic check demonstrates ingestion and retrieval. Its output scores are plumbing checks.

## A real run

1. **LLM endpoint.** Use any OpenAI-compatible endpoint. The published run sent everything to Claude Haiku through
   a Claude subscription with [`sdk_proxy.py`](sdk_proxy.py), so it cost $0 extra (see below).
   ```bash
   export BAKEOFF_LLM_BASE_URL='http://127.0.0.1:8898/{tag}/v1'   # {tag} -> <system>, <system>-reader, judge
   export BAKEOFF_LLM_API_KEY=...                                  # or any string for a local proxy
   export BAKEOFF_MODEL=claude-haiku-4-5   # model id the proxy advertises; it runs the CLI's `haiku` alias (Haiku 5.5 as of Dec 2026)
   pip install openai
   ```
2. **Corpus.** `python -m bakeoff.build_corpus --state-db ~/.hermes/state.db --days 30 [--notes-dir <md folder>]`.
   It reads read-only and applies the plugin's scrubber.
3. **Questions.** Write about 40 questions with gold answers, each citing the session it comes from. Mix the
   categories `policy`, `decision`, `kanban`, `changed` (only the newest value counts) and `abstain` (no answer
   exists). See `../report/questions_scrubbed.json` for the shape. Then **freeze them before running anything**:
   `python -m bakeoff.freeze my_questions.json`.
4. **Systems.** Run `python -m bakeoff.run_baselines ingest|ask nomem|grep|vault` for the three no-server systems.
   The adapters for the ten systems in the published tests (six in round 1, four in round 2) are in
   `adapters/`. Each needs that system installed:
   `honcho` and `memanto` use the Docker stacks in `stacks/`, `hindsight` uses `stacks/hindsight_daemon.sh`,
   `limbic` needs `LIMBIC_SRC` and `HERMES_AGENT_DIR`, and `byterover` needs the `brv` CLI. Each file's docstring
   gives its usage (`python -m bakeoff.adapters.<name> ...`).
5. **Grade.** Run `python -m bakeoff.judge <systems...>`, then `python -m bakeoff.analyze`. Hand-check a random
   sample. Put any grade you change in `results/hand_overrides.json`, so it is visible in the scorecard.

## Running on a Claude subscription (`sdk_proxy.py`)

`sdk_proxy.py` is a local endpoint on 127.0.0.1 that speaks the OpenAI chat-completions and Anthropic Messages
formats and answers each request with one headless Claude Code CLI call (`claude -p`, the runtime the Claude
Agent SDK drives), signed in to your subscription. It removes any `ANTHROPIC_*` key from the CLI's environment,
forces one model (`PROXY_MODEL`, default `haiku`), emulates tool calls and JSON-schema output, and writes token
counts and the CLI's API-list-price cost per call to `$PROXY_LOG_DIR/usage.jsonl` (no prompt or answer text).
`GET /_status` sums them per tag, which is where the report's API-equivalent costs come from.

```bash
pip install starlette uvicorn          # and the claude CLI, signed in once with `claude`
python -m bakeoff.sdk_proxy            # 127.0.0.1:8898
export BAKEOFF_LLM_BASE_URL='http://127.0.0.1:8898/{tag}/v1' BAKEOFF_LLM_API_KEY=local
```

Point the products' own LLM settings at the same address (see `stacks/honcho/honcho.env.example`). Embeddings are
not served; use a local embedder. **Check your subscription's terms and usage limits before routing background
workloads through it.** Ingest for some systems makes thousands of calls, and they count against the same limits
as your interactive use.

## Files

| File | Role |
|---|---|
| `common.py` | Paths (`BAKEOFF_DIR`), LLM client, the shared reader prompt, answer logging |
| `sdk_proxy.py` | Optional local OpenAI/Anthropic-compatible endpoint backed by a Claude subscription |
| `build_corpus.py` | History → `corpus/episodes.jsonl` (or `--sample`) |
| `freeze.py` | Freezes questions with the corpus hash |
| `run_baselines.py` | `nomem`, `grep` (ripgrep or a pure-Python fallback), `vault` (the plugin's index) |
| `adapters/` | Round 1: Honcho, Hindsight, Memanto, Mem0, Limbic, ByteRover. Round 2: Hermes `session_search`, Mnemosyne, OpenViking, Mnemoteca |
| `parallel.py` | Runs recall serially (clean latency) and the reader 3 at a time; used by the round-2 adapters |
| `stacks/` | Docker Compose and daemon scripts for the server-based systems |
| `replay_items.py` | Round 3: corpus → `corpus/replay_items.json` (sessions as turns, oldest first) |
| `replay.py` | Round 3: replays every turn through a memory provider's Hermes hooks via Hermes' `MemoryManager` (isolated `HERMES_HOME`), then asks each question as a fresh chat (auto-recall, `--tool`, `--native`) |
| `replay_store.py`, `replay_md.py`, `replay_mnemoteca.py` | Round 3: the same replay into a Hermes session store (`session_search`, vault-memory), a Markdown log (ripgrep), and Mnemoteca's AGENTS.md workflow |
| `judge.py`, `analyze.py` | Grading and the scorecard |
| `sample/` | A synthetic corpus (fictional user, project and IDs) and 8 questions |
