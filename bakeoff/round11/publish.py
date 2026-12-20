"""Round 11: write the public files (aggregates only for the private set; per-question grades for LongMemEval-S).

  python -I publish.py <repo>/report
"""
import json
import os
import sys
from pathlib import Path

R11 = Path(os.environ["R11"])
RES = R11 / "results"


def jl(p):
    return [json.loads(x) for x in open(p)]


def main(out):
    out = Path(out)
    priv = json.loads((RES / "private/summary.json").read_text())
    lme = json.loads((RES / "lme/summary.json").read_text())
    ev = json.loads((RES / "lme/evidence.json").read_text())
    card = {
        "round": "11",
        "plugin": "yantrikdb-hermes-plugin 0.36.0 (PyPI wheel sha256 46ba84b7...0063), engine yantrikdb 0.30.0, default extras",
        "prereg_commit": "a2242213bb73d41c837c66821f6de0dcb44aad76",
        "private_42": {k: priv[k] for k in ("seed", "n_boot", "runs", "cut_chars", "sets", "arms", "diffs", "lme_arm")},
        "private_42_posthoc_D_minus_D4": priv.get("posthoc_D_minus_D4"),
        "lme_s_500": lme,
        "lme_s_evidence": {k: v for k, v in ev.items()},
    }
    (out / "round11_scorecard.json").write_text(json.dumps(card, indent=1) + "\n")
    grades = {}
    for which in ("haiku", "gpt"):
        for arm in ("vault", "B"):
            for r in jl(RES / f"lme/judge_{which}_{arm}.jsonl"):
                grades.setdefault(r["question_id"], {"type": r["question_type"]})[f"{arm}_{which}"] = int(r["label"])
    evr = {}
    for r in jl(RES / "lme/evidence_rows.jsonl"):
        evr.setdefault(r["question_id"], {})[r["arm"]] = {k: int(r[k]) for k in
                                                          ("turn_any", "turn_all", "session_any", "session_all")}
    for q, e in evr.items():
        grades.setdefault(q, {})["evidence"] = e
    (out / "round11_lme_grades_by_question.json").write_text(json.dumps(dict(sorted(grades.items())), indent=0) + "\n")
    print("wrote", out / "round11_scorecard.json", out / "round11_lme_grades_by_question.json")


if __name__ == "__main__":
    main(sys.argv[1])
