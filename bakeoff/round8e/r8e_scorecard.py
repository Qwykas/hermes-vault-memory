"""Round 8e: build report/round8e_scorecard.json and report/round8e_grades_by_question.json from the raw results.

  python3 -I src/r8e_scorecard.py <repo_dir>
"""
import glob
import json
import os
import sys
from pathlib import Path

R = Path(os.environ["R8D"])
RES = R / "results/r8e"
repo = Path(sys.argv[1])
S = json.load(open(RES / "summary.json"))
pre = json.load(open(sorted(glob.glob(str(RES / "PREFLIGHT_*.json")))[-1]))
dele = sorted(p for p in glob.glob(str(RES / "DELETE_ALL_*.json")) if "dryrun" not in p)
dl = json.load(open(dele[-1])) if dele else None
pc = json.load(open(RES / "privacy_check.json"))
# Same summary shape as round 8d's scorecard: counts only, never the matched text (it would reveal the pattern).
priv = {"requests_audited": pc["requests"], "r8e_requests": pc["r8e_requests"], "r8e_by_path": pc["r8e_by_path"],
        "regex_hits": pc["privacy_regex_hits"], "hits_outside_verbatim_lme": len(pc["unexplained_hits"]),
        "non_lme_fields": len(pc["non_lme_fields"]), "clean": pc["clean"]}
costs = S["retrieval_costs"]
by_arm = {}
for c in costs:
    a = by_arm.setdefault(c["arm"], {"n": 0, "cost_cents": 0.0, "out_tokens": 0, "pilot_cost_cents": 0.0})
    a["n"] += c["n"]
    a["cost_cents"] = round(a["cost_cents"] + c["cost_cents"], 4)
    a["out_tokens"] += c["out_tokens"]
    if c["pilot"]:
        a["pilot_cost_cents"] = round(c["cost_cents"], 4)
start = pre["balance_before_cents"]
end = dl["balance_after_cents"] if dl and "balance_after_cents" in dl else None
card = {
    "round": "8e",
    "system": "Wontopos WOS on the vendor-restored round 8d stores (r8d-q001..r8d-q500)",
    "benchmark": "LongMemEval-S, 500 questions (longmemeval_s_cleaned.json)",
    "reader": "Claude Haiku 5.5 via Claude subscription (Agent SDK proxy), round 6 LME reader prompt, max_tokens 1500 (round 8d, unchanged)",
    "judge": "LongMemEval official get_anscheck_prompt on gpt-6.1-sol over the ChatGPT plan (round 8d, unchanged)",
    "stats": "paired bootstrap over questions, 10,000 resamples, seed 6",
    "arms": {
        "search_verify3_expand": "F: X-WOS-Model tablet-2, /memory/search {user_id, query, verify: 3, expand: true}",
        "search_scroll2": "G: X-WOS-Model scroll-2, /memory/search {user_id, query}",
        "recall_scroll2": "G2: X-WOS-Model scroll-2, /memory/recall {user_id, query}",
    },
    "results": S["summary"],
    "round8d_reference_accuracy": S["round8d_reference_accuracy"],
    "preflight": {k: v for k, v in pre.items() if k not in ("per_store",)},
    "retrieval_costs": {"by_arm": by_arm, "calls": costs},
    "credit": {"balance_start_cents": start, "balance_end_cents": end,
               "used_cents": round(start - end, 4) if end is not None else None, "paid_by_us_cents": 0},
    "privacy_check": priv,
    "stores_deleted": ({k: v for k, v in dl.items() if k not in ("before", "after", "per_store")} if dl else None),
}
(repo / "report/round8e_scorecard.json").write_text(json.dumps(card, indent=1) + "\n")
g = json.load(open(RES / "grades_by_question.json"))
(repo / "report/round8e_grades_by_question.json").write_text(json.dumps(g, indent=0) + "\n")
print(json.dumps(card["credit"]), json.dumps(card["stores_deleted"])[:600])
