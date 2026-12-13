"""Round 10 LLM call counts per arm, from the proxy usage log (Haiku) and the GPT judge result files.

  python -I calls.py <proxy-usage.jsonl>   -> results/calls.json
Tags exclude smoke tests (r10-smoke, r10-pilot). Build calls are one-off per corpus; reader/judge calls are per run.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common10 as c  # noqa: E402


def main():
    rows = c.jsonl(sys.argv[1])
    n = Counter(r["tag"] for r in rows if r["tag"].startswith("r10-") and r["tag"] not in ("r10-smoke", "r10-pilot"))
    tok = Counter()
    for r in rows:
        tok[r["tag"]] += r.get("inp", 0) + r.get("cache_read", 0) + r.get("cache_write", 0) + r.get("out", 0)
    gpt, hj = Counter(), Counter()
    for p in (c.RES / "judge_gpt").glob("*.jsonl"):
        gpt[p.stem.split("_")[0]] += len(c.jsonl(p))
    for p in (c.RES / "judge_haiku").glob("*.jsonl"):
        hj[p.stem.split("_")[0]] += len(c.jsonl(p))
    out = {"haiku_calls_by_tag": dict(sorted(n.items())), "haiku_tokens_by_tag": {k: tok[k] for k in sorted(n)},
           "haiku_errors": sum(1 for r in rows if r["tag"].startswith("r10-") and r.get("error")),
           "gpt_judge_calls_by_arm": dict(sorted(gpt.items())),
           "haiku_judge_rows_by_arm": dict(sorted(hj.items())),
           "build_calls": {"A": 0, "B": n["r10-B-extract"], "C": n["r10-C-replay"], "D": 0,
                           "private_B": n["r10-priv-B-extract"], "private_C": n["r10-priv-C-replay"]}}
    (c.RES / "calls.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
