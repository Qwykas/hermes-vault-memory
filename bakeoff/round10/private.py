"""Round 10 secondary (private) set: round 7 superseded scenarios U1-U8 and round 5b changed-fact questions C01-C07.

Reads private data from env only, writes to $R10/private/results (never published; aggregates go in the report):
  R10_PRIV_VAULT   round 7's vault notes (round 6's 321 session notes + 3 forgetting notes, which are excluded)
  R10_PRIV_INDEX   round 7's vault index (sqlite)
  R6_QUESTIONS     round 6 questions_frozen.json (C01-C07; same text as round 5b)
  R7_PAD_CTX, R6_PAD_CTX  rounds 7 and 6 frozen vault@pad captures (arm A, and the hit order for B and C)
  R7_SCENARIOS     round 7 scenarios file;  BAKEOFF_USER_LABEL, BAKEOFF_LLM_BASE_URL as rounds 6 and 7

  python private.py build_b | build_c          # overlays over the 321 notes in date order (same prompts as LME)
  python private.py ctx                        # contexts for A, B, C
  python private.py read <run> [workers]       # reader + Haiku judge (round 7 prompts for U, round 6 for C)
  python private.py judge_gpt <run>            # GPT second judge (HERMES_HOME unset)
  python private.py stats --seed 6
"""
import argparse
import json
import os
import random
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common10 as c  # noqa: E402
import overlay_build as ob  # noqa: E402

OUT = c.R / "private/results"
VAULT = Path(os.environ.get("R10_PRIV_VAULT", "."))
INDEX = Path(os.environ.get("R10_PRIV_INDEX", "."))
U_IDS = [f"U{i}" for i in range(1, 9)]
C_IDS = [f"C0{i}" for i in range(1, 8)]
TOP_K, PER_FILE, BUDGET = 40, 6000, 33000


def notes():
    """[(rel_path, pseudo_lme_date, title, body)] for the 321 session notes, in date order."""
    out = []
    for p in sorted(VAULT.rglob("*.md")):
        t = p.read_text()
        m = re.search(r"^session_id: (\S+)", t, re.M)
        if not m or m.group(1).startswith("r7f-"):
            continue
        d = re.search(r"^date: (\d{4})-(\d{2})-(\d{2})", t, re.M).groups()
        tm = (re.search(r'^time: "?(\d{2}:\d{2})', t, re.M) or [None, "00:00"])[1]
        title = (re.search(r'^title: "?(.*?)"?$', t, re.M) or [None, ""])[1]
        body = t.split("\n---\n", 1)[1] if "\n---\n" in t else t
        out.append((str(p.relative_to(VAULT)), f"{d[0]}/{d[1]}/{d[2]} (n) {tm}", title, body))
    out.sort(key=lambda x: (c.date_key(x[1]), x[0]))
    return out


def build_b(workers=6):
    cache = OUT / "B_extract.jsonl"
    done = {r["path"] for r in c.jsonl(cache) if not r.get("error")}
    ns = [n for n in notes() if c.CHANGE_RE.search(n[3]) and n[0] not in done]
    print("private B jobs", len(ns), flush=True)

    def run(n):
        c.check_stop()
        path, d, _, body = n
        rec = {"path": path}
        try:
            r = c.client("r10-priv-B-extract").chat.completions.create(
                model="claude-haiku-4-5", max_tokens=1500,
                messages=[{"role": "system", "content": ob.B_SYSTEM},
                          {"role": "user", "content": ob.B_USER.format(date=d, preds=ob.PRED_LIST,
                                                                      text=body[: c.SESSION_CAP])}],
                response_format={"type": "json_schema", "json_schema": {"name": "facts", "schema": ob.B_SCHEMA}})
            rec["facts"] = json.loads(ob.c_strip(r.choices[0].message.content or "")).get("facts", [])
        except Exception as ex:  # noqa: BLE001
            rec["error"] = str(ex)[:300]
        c.append(cache, rec)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, ns))
    ext = {r["path"]: r for r in c.jsonl(cache) if not r.get("error")}
    ov = c.Overlay()
    for path, d, _, body in notes():
        for f in ext.get(path, {}).get("facts", []) if c.CHANGE_RE.search(body) else []:
            ph = (f.get("change_phrase") or "").strip()
            if ph and ph.lower() in body.lower() and c.CHANGE_RE.search(ph):
                ov.write(f.get("entity", ""), f.get("predicate", ""), f.get("value", ""), path, d, change=True)
    (OUT / "B_table.json").write_text(json.dumps(ov.dump()))
    print("private B rows", len(ov.rows))


def build_c():
    log = OUT / "C_log.jsonl"
    prior = {r["path"]: r for r in c.jsonl(log) if not r.get("error")}
    ov = c.Overlay()
    for i, (path, d, _, body) in enumerate(notes()):
        if path not in prior:
            c.check_stop()
            prompt = ob.C_USER.format(sid=f"n{i:03d}", date=d, preds=ob.PRED_LIST, table=ob.table_text(ov),
                                      text=body[: c.SESSION_CAP])
            r = c.client("r10-priv-C-replay").chat.completions.create(
                model="claude-haiku-4-5", max_tokens=1500, tools=[ob.C_TOOL], tool_choice="auto",
                messages=[{"role": "system", "content": ob.C_SYSTEM}, {"role": "user", "content": prompt}])
            calls = []
            for tc in (r.choices[0].message.tool_calls or [])[: ob.C_WRITES_CAP]:
                try:
                    calls.append(json.loads(tc.function.arguments or "{}"))
                except json.JSONDecodeError:
                    pass
            prior[path] = {"path": path, "writes": calls}
            c.append(log, prior[path])
        for w in prior[path]["writes"]:
            ov.write(w.get("entity", ""), w.get("predicate", ""), w.get("value", ""), path, d)
    (OUT / "C_table.json").write_text(json.dumps(ov.dump()))
    print("private C rows", len(ov.rows))


def items():
    S = {s["id"]: s for s in json.load(open(os.environ["R7_SCENARIOS"]))["scenarios"]}
    Q = {q["id"]: q for q in json.load(open(os.environ["R6_QUESTIONS"]))["questions"]}
    for q in Q.values():
        q.setdefault("gold", q.get("truth", ""))
    return [("U", S[i]) for i in U_IDS] + [("C", Q[i]) for i in C_IDS]


def query(kind, it):
    return it["situation"] if kind == "U" else it["question"]


BLOCK = re.compile(r"\n\n(?=### \[\d+\] [^\n]*\nnote: )")


def stored_hits(kind, it):
    """The frozen padded vault capture of the round the item comes from (round 7 for U, round 6 for C), split into
    its hit blocks. Arm A is this capture cut to 33,000 chars, byte-identical to those rounds."""
    p = os.environ["R7_PAD_CTX"] if kind == "U" else os.environ["R6_PAD_CTX"]
    ref = next(json.loads(x)["context"] for x in open(p) if json.loads(x)["qid"] == it["id"])
    out = []
    for b in BLOCK.split(ref):
        m = re.match(r"### \[\d+\] ([^\n]*)\nnote: (\S+) \| date: (\S+) \| bm25: (\S+)\n\n", b)
        out.append({"title": m.group(1), "path": m.group(2), "date": m.group(3), "score": m.group(4),
                    "excerpt": b[m.end():]})
    return ref, out


def ctx():
    from bakeoff import run_baselines as rb
    from vault_memory.index import best_window
    meta = {p: (d, t, b) for p, d, t, b in notes()}
    date_of = {p: v[0] for p, v in meta.items()}
    tables = {a: c.Overlay.load(json.loads((OUT / f"{a}_table.json").read_text())) for a in ("B", "C")}
    out = OUT / "ctx.jsonl"
    out.unlink(missing_ok=True)
    for kind, it in items():
        q = query(kind, it)
        ref, hits = stored_hits(kind, it)
        for arm in ("A", "B", "C"):
            if arm == "A":
                c.append(out, {"id": it["id"], "kind": kind, "arm": arm, "context": ref[:BUDGET], "fired": 0})
                continue
            blocks, seen, fired, queue = [], set(), [], list(hits)
            while queue:
                h = queue.pop(0)
                if h["path"] in seen:
                    continue
                seen.add(h["path"])
                block = (f"### [{len(blocks) + 1}] {h['title']}\nnote: {h['path']} | date: {h['date']} | "
                         f"bm25: {h['score']}\n\n{h['excerpt']}")
                pulls = []
                if h["path"] in meta:
                    for note, t, why in c.overlay_notes(tables[arm], h["path"], meta[h["path"]][0], h["excerpt"],
                                                        date_of):
                        block += note
                        fired.append({"why": why})
                        if t not in seen:
                            d, title, body = meta[t]
                            pulls.append({"path": t, "title": title, "date": d[:10].replace("/", "-"),
                                          "score": "overlay", "excerpt": best_window(body, q, PER_FILE, rb.STOP)})
                blocks.append(block)
                queue = pulls + queue
            c.append(out, {"id": it["id"], "kind": kind, "arm": arm, "context": "\n\n".join(blocks)[:BUDGET],
                           "fired": len(fired)})
    print("private contexts written")


def read(run, workers=4):
    from bakeoff import common
    from bakeoff.judge import grade
    from bakeoff.round7.prompts import SCORES
    from bakeoff.round7.read import judge as r7_judge
    from bakeoff.round7.read import read as r7_read
    its = {it["id"]: (k, it) for k, it in items()}
    out = OUT / f"answers_r{run}.jsonl"
    done = {(r["id"], r["arm"]) for r in c.jsonl(out) if r["label"] != "ERROR"}
    jobs = [r for r in c.jsonl(OUT / "ctx.jsonl") if (r["id"], r["arm"]) not in done]

    def go(r):
        c.check_stop()
        kind, it = its[r["id"]]
        try:
            if kind == "U":
                ans = r7_read(f"r10-priv-read-{r['arm']}", it["situation"], r["context"])
                g = r7_judge(it, ans, tag="r10-priv-judge")
                sc = SCORES[it["category"]].get(g.get("label"))
            else:
                ans = common.reader(f"r10-priv-read-{r['arm']}", it["question"], r["context"])
                g = grade(it, ans)
                sc = {"correct": 1.0, "partial": 0.5}.get(g.get("label"), 0.0)
        except Exception as ex:  # noqa: BLE001
            ans, g, sc = "", {"label": "ERROR", "why": str(ex)[:200]}, None
        c.append(out, {"id": r["id"], "kind": kind, "arm": r["arm"], "run": run, "answer": ans,
                       "label": g.get("label"), "score": sc})

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(go, jobs))


def judge_gpt(run):
    assert "HERMES_HOME" not in os.environ
    import importlib.util
    # loaded by path under another name: the module drops every bakeoff.* entry from sys.modules while it loads,
    # which breaks a normal package import of itself
    spec = importlib.util.spec_from_file_location(
        "r7_gpt_judge", Path(__file__).resolve().parent.parent / "round7" / "gpt_judge.py")
    g7 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g7)
    its = {it["id"]: (k, it) for k, it in items()}
    S = {it["id"]: it for k, it in items() if k == "U"}
    out = OUT / f"gpt_r{run}.jsonl"
    done = {(r["id"], r["arm"]) for r in c.jsonl(out) if r["label"] != "ERROR"}
    for r in c.jsonl(OUT / f"answers_r{run}.jsonl"):
        if r["label"] == "ERROR" or (r["id"], r["arm"]) in done:
            continue
        kind, it = its[r["id"]]
        if kind == "U":
            g = g7.grade({"arm": r["arm"], "qid": r["id"], "answer": r["answer"]}, S, "gpt-6.1-sol")
            sc = g7.SCORES[it["category"]].get(g["label"])
        else:
            g = g7.g6.grade({"key": r["id"], "question": it["question"], "gold": it["gold"],
                             "category": it["category"], "answer": r["answer"]}, "gpt-6.1-sol")
            sc = {"correct": 1.0, "partial": 0.5}.get(g["label"], 0.0)
        c.append(out, {"id": r["id"], "kind": kind, "arm": r["arm"], "run": run, "label": g["label"], "score": sc})


def stats(seed, runs):
    res = {"seed": seed, "runs": runs}
    for judge, pat in (("haiku", "answers_r{}.jsonl"), ("gpt", "gpt_r{}.jsonl")):
        sc = {}
        for run in runs:
            for r in c.jsonl(OUT / pat.format(run)):
                if r["score"] is not None and r["label"] != "ERROR":
                    sc.setdefault((r["arm"], r["id"]), {})[run] = r["score"]
        m = {k: statistics.mean(v.values()) for k, v in sc.items() if len(v) == len(runs)}
        for subset, ids in (("all15", U_IDS + C_IDS), ("U", U_IDS), ("C", C_IDS)):
            for arm in ("A", "B", "C"):
                v = [m[(arm, i)] for i in ids if (arm, i) in m]
                if v:
                    res.setdefault(judge, {}).setdefault(subset, {})[arm] = {"n": len(v),
                                                                             "score": round(100 * statistics.mean(v), 1)}
            for arm in ("B", "C"):
                d = [m[(arm, i)] - m[("A", i)] for i in ids if (arm, i) in m and ("A", i) in m]
                if d:
                    rng = random.Random(seed)
                    bs = sorted(statistics.mean(d[rng.randrange(len(d))] for _ in d) for _ in range(10000))
                    res[judge][subset][f"{arm}-A"] = {"diff": round(100 * statistics.mean(d), 1),
                                                      "ci95": [round(100 * bs[250], 1), round(100 * bs[9749], 1)]}
    (OUT / "summary_private.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "build_b":
        build_b()
    elif cmd == "build_c":
        build_c()
    elif cmd == "ctx":
        ctx()
    elif cmd == "read":
        read(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 4)
    elif cmd == "judge_gpt":
        judge_gpt(int(sys.argv[2]))
    elif cmd == "stats":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--seed", type=int, required=True)
        ap.add_argument("--runs", default="1,2,3")
        a = ap.parse_args()
        stats(a.seed, [int(x) for x in a.runs.split(",")])
