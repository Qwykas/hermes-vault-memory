"""Round 8d pilot: WOS Tablet 2 on a stratified LongMemEval-S sample, within the free credit.

  python -I src/pilot.py pick                 # write results/pilot_ids.json (seeded, one per type, priority order)
  python -I src/pilot.py ingest [max_q]       # ingest in priority order while the balance covers the next question
  python -I src/pilot.py retrieve             # search default / search verify=3 / recall default for ingested qs
  python -I src/pilot.py delete               # drop every r8d store, list collections after

Ingest follows the vendor's own published BEAM ingest (beam1m-tablet-2/scripts/beam_ingest.py):
one store per question, one /memory/store per turn in session order, metadata.speaker "me" for assistant
turns, metadata.event_date = the session's date (RFC 3339), content cut at 8,000 chars as theirs is.
conversation_id = a neutral "sNNN" index (LME's own session ids contain "answer_" and would leak the gold).
Store ids are neutral (r8d-qNNN); the local map is results/pilot_stores.json.
"""
import os
import hashlib
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import wos_client as w  # noqa: E402

R = Path(os.environ["R8D"])
D = json.load(open(R / "data/lme/longmemeval_s_cleaned.json"))
BY = {e["question_id"]: e for e in D}
MAX_CHARS = 8000
PRIORITY = ["multi-session", "temporal-reasoning", "knowledge-update", "single-session-user",
            "single-session-assistant", "single-session-preference"]
RES = R / "results"
RES.mkdir(exist_ok=True)


def rfc(d):  # '2023/05/20 (Sat) 02:21' -> '2023-05-20T02:21:00Z'
    day, _, hm = d.split(" ")
    return day.replace("/", "-") + "T" + hm + ":00Z"


def usage():
    for a in range(10):
        try:
            r, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="usage")
            return r
        except w.WosError as e:
            if e.status == 429:
                time.sleep(15)
                continue
            raise
    raise RuntimeError("usage unavailable")


def pick():
    rng = random.Random(8)
    ids = []
    for rnd in range(3):  # three passes over the types, so a 12-q pilot is 2 per type in priority order
        for t in PRIORITY:
            pool = sorted(e["question_id"] for e in D if e["question_type"] == t and "_abs" not in e["question_id"]
                          and e["question_id"] not in ids)
            ids.append(rng.choice(pool))
    json.dump({"seed": 8, "order": ids}, open(RES / "pilot_ids.json", "w"), indent=1)
    print(ids)


def turns_of(e):
    out = []
    for si, (date, sess) in enumerate(zip(e["haystack_dates"], e["haystack_sessions"])):
        for ti, t in enumerate(sess):
            c = t["content"].strip()
            if not c:
                continue
            md = {"event_date": rfc(date), "conversation_id": f"s{si:03d}"}
            if t["role"] == "assistant":
                md["speaker"] = "me"
            out.append((si, ti, c[:MAX_CHARS], md))
    return out


def ingest(max_q=12):
    ids = json.load(open(RES / "pilot_ids.json"))["order"][:max_q]
    smap_p = RES / "pilot_stores.json"
    smap = json.load(open(smap_p)) if smap_p.exists() else {}
    led_p = RES / "pilot_ingest.jsonl"
    done = {json.loads(l)["question_id"] for l in open(led_p)} if led_p.exists() else set()
    per_q_cost = per_q_chars = None
    if led_p.exists():  # measured cost per stored char from earlier questions
        prev = [json.loads(l) for l in open(led_p)]
        per_q_cost, per_q_chars = sum(p["cost_cents"] for p in prev), sum(p["chars"] for p in prev)
    for k, qid in enumerate(ids):
        if qid in done:
            continue
        e = BY[qid]
        tl = turns_of(e)
        chars = sum(len(c) for _, _, c, _ in tl)
        u0 = usage()
        bal = u0["balance_cents"]
        est = (per_q_cost / per_q_chars * chars) if per_q_cost else chars / 4 / 1e6 * 500 + len(tl) * 0.01
        margin = float(__import__("os").environ.get("R8D_MARGIN_CENTS", "25"))
        if bal < est + margin:  # keep cents for the retrieval arms (measured ~1.3c per question for 3 arms)
            print(f"STOP before {qid}: balance {bal:.2f}c < est {est:.2f}c + {margin}c margin", flush=True)
            break
        store = smap.get(qid) or f"r8d-q{len(smap) + 1:03d}"
        smap[qid] = store
        json.dump(smap, open(smap_p, "w"), indent=1)
        try:
            w.call("POST", "/api/v1/memory/collection", {"user_id": store}, tag="create")
        except w.WosError as ex:
            if ex.status != 409:
                raise
        t0 = time.time()
        fails, lat = 0, []
        for n, (si, ti, c, md) in enumerate(tl):
            idem = "r8d-" + hashlib.sha256(f"{store}|{si}|{ti}|{c}".encode()).hexdigest()[:40]
            t1 = time.time()
            try:
                _, dt, _ = w.call("POST", "/api/v1/memory/store", {"user_id": store, "content": c, "metadata": md},
                                  tag=f"store:{store}", idem=idem)
                lat.append(dt)
            except w.WosError as ex:
                fails += 1
                print(f"  fail {store} s{si} t{ti}: {ex}", flush=True)
                if ex.status == 402:
                    print("BALANCE EXHAUSTED (402); stopping", flush=True)
                    return
            # 150 req/min: keep under ~2.3/s
            time.sleep(max(0.0, 0.43 - (time.time() - t1)))
            if n % 100 == 0:
                print(f"  {store} {n}/{len(tl)}", flush=True)
        el = time.time() - t0
        time.sleep(8)
        u1 = usage()
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": store}, tag="stats")
        cost = u1["key"]["cost_cents"] - u0["key"]["cost_cents"]
        rec = {"question_id": qid, "type": e["question_type"], "store": store, "turns": len(tl), "chars": chars,
               "fails": fails, "secs": round(el, 1), "store_p50_s": round(sorted(lat)[len(lat) // 2], 3) if lat else None,
               "cost_cents": round(cost, 4),
               "in_tokens": u1["key"]["input_tokens"] - u0["key"]["input_tokens"],
               "out_tokens": u1["key"]["output_tokens"] - u0["key"]["output_tokens"],
               "requests": u1["key"]["requests"] - u0["key"]["requests"],
               "balance_after_cents": u1["balance_cents"], "stats": st}
        with open(led_p, "a") as f:
            f.write(json.dumps(rec) + "\n")
        per_q_cost, per_q_chars = cost, chars
        print(json.dumps(rec), flush=True)


def fmt(m):
    who = "assistant" if (m.get("speaker") == "me") else "user"
    t = m.get("time") or m.get("event_date") or ""
    return f"[{t}] {who}: {m.get('content', '').strip()}"


def retrieve():
    smap = json.load(open(RES / "pilot_stores.json"))
    ing = {json.loads(l)["question_id"]: json.loads(l) for l in open(RES / "pilot_ingest.jsonl")}
    out_p = RES / "pilot_retrieval.jsonl"
    done = {(json.loads(l)["question_id"], json.loads(l)["arm"]) for l in open(out_p)} if out_p.exists() else set()
    arms = {
        "search_default": ("/api/v1/memory/search", {}),
        "search_verify3": ("/api/v1/memory/search", {"verify": 3}),
        "recall_default": ("/api/v1/memory/recall", {}),
    }
    for qid in ing:
        e, store = BY[qid], smap[qid]
        for arm, (path, extra) in arms.items():
            if (qid, arm) in done:
                continue
            u0 = usage()
            body = {"user_id": store, "query": e["question"], **extra}
            r, dt, h = w.call("POST", path, body, tag=f"{arm}:{store}", timeout=180)
            time.sleep(6)
            u1 = usage()
            rec = {"question_id": qid, "arm": arm, "secs": round(dt, 3), "raw": r,
                   "cost_cents": round(u1["key"]["cost_cents"] - u0["key"]["cost_cents"], 4),
                   "in_tokens": u1["key"]["input_tokens"] - u0["key"]["input_tokens"],
                   "out_tokens": u1["key"]["output_tokens"] - u0["key"]["output_tokens"]}
            with open(out_p, "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(qid, arm, rec["secs"], "s", rec["out_tokens"], "out tok", rec["cost_cents"], "c", flush=True)


def delete():
    smap = json.load(open(RES / "pilot_stores.json"))
    log = []
    for qid, store in smap.items():
        try:
            r, _, _ = w.call("DELETE", "/api/v1/memory/collection", {"user_id": store}, tag="delete")
            log.append({"store": store, "deleted": True, "resp": r})
        except w.WosError as ex:
            log.append({"store": store, "deleted": False, "status": ex.status, "err": str(ex)[:200]})
    after, _, _ = w.call("GET", "/api/v1/memory/collections", tag="delete-check")
    json.dump({"deletes": log, "collections_after": after, "at": time.time()},
              open(RES / "pilot_delete.json", "w"), indent=1)
    print(json.dumps(log), json.dumps(after))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    {"pick": lambda: pick(), "ingest": lambda: ingest(int(rest[0]) if rest else 12),
     "retrieve": lambda: retrieve(), "delete": lambda: delete()}[cmd]()
