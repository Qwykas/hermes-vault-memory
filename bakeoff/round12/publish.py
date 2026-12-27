"""Round 12 public files (labels, scores, counts only; no scenario, context, answer or memory text).

  python -m bakeoff.round12.publish <report_dir>
writes round12_scorecard.json, round12_grades_by_question.json, round12_forgetting.json
"""
import json
import sys
from pathlib import Path

from bakeoff import common

RES = common.RESULTS


def main():
    dst = Path(sys.argv[1])
    summ = json.load(open(RES / "r12_summary.json"))
    gpt = {(r["arm"], r["qid"]): r["label"] for r in map(json.loads, open(RES / "r12_gpt.jsonl"))}
    st = {(r["arm"], r["qid"]): r for r in map(json.loads, open(RES / "r12_stages.jsonl"))}
    rows = []
    for r in map(json.loads, open(RES / "r12_answers.jsonl")):
        k = (r["arm"], r["qid"])
        s = st.get(k, {})
        rows.append({"qid": r["qid"], "category": r["category"], "arm": r["arm"], "label": r["label"],
                     "score": r["score"], "gpt_label": gpt.get(k), "stage": s.get("stage"),
                     "current_in_store": s.get("in_store"), "current_in_context": s.get("cur_in_ctx"),
                     "stale_in_context": s.get("stale_in_ctx"), "context_chars": r["context_chars"]})
    rows.sort(key=lambda x: (x["arm"], x["qid"]))
    json.dump(rows, open(dst / "round12_grades_by_question.json", "w"), indent=1)
    card = {k: summ[k] for k in ("stats", "stages", "gpt_paired", "haiku_vs_vault", "near_novel", "store")}
    json.dump(card, open(dst / "round12_scorecard.json", "w"), indent=1)
    keep = ("step", "arm", "fid", "context_chars", "sessions", "lessons", "glossary_rows")
    forget = []
    for r in summ.get("forget", []):
        o = {k: r[k] for k in keep if k in r}
        if "context_leak" in r:
            o["context_leak"] = len(r["context_leak"])
        if "answer_leak" in r:
            o["answer_leak"] = len(r["answer_leak"])
        if r["step"] == "delete":
            o["lessons_removed"], o["adrs_removed"] = len(r["lessons"]), len(r["adrs"])
        if r["step"] == "residue":
            o["residue"] = {f: {k: len(v) for k, v in r[f].items()} for f in ("F1", "F2", "F3", "F4")}
        forget.append(o)
    json.dump(forget, open(dst / "round12_forgetting.json", "w"), indent=1)
    print("published", len(rows), "grades")


if __name__ == "__main__":
    main()
