"""Round 8d full run: ingest all 500 LongMemEval-S questions into WOS Tablet 2.

Same ingest as the pilot (src/pilot.py turns_of: the vendor's published BEAM ingest), one store per
question, one /memory/store per turn. Questions run type by type (PRIORITY order) so a budget stop
leaves whole question types complete. Several questions run at once behind one shared rate limiter
(150 requests/min tier-1 limit; we target 140 to leave room for usage polls).

Budget guard (never pay): before each question, est = chars/4.82 tokens * $5/M + turns * $0.0001,
x1.05. A new question starts only if balance - in_flight_estimates - est >= RESERVE (retrieval arms).
A 402 stops everything.

  python3 -I src/full_ingest.py [workers]
"""
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import wos_client as w  # noqa: E402
from pilot import BY, D, PRIORITY, turns_of  # noqa: E402

R = Path(os.environ["R8D"])
RES = R / "results"
SMAP_P = RES / "full_stores.json"
LED_P = RES / "full_ingest.jsonl"
STOP_P = RES / "STOP"  # touch to stop scheduling new questions
RESERVE_CENTS = float(os.environ.get("R8D_RESERVE_CENTS", "1300"))
IDEM_GEN = os.environ.get("R8D_IDEM_GEN", "g2")  # fresh keys after the 2026-12-12 recovery delete
RPM = float(os.environ.get("R8D_RPM", "140"))
CPT = 4.82

_lock = threading.Lock()
_stop = threading.Event()
_inflight = {}


class Bucket:
    def __init__(self, rpm):
        self.gap = 60.0 / rpm
        self.next = time.time()
        self.l = threading.Lock()

    def take(self):
        with self.l:
            now = time.time()
            t = max(now, self.next)
            self.next = t + self.gap
        d = t - time.time()
        if d > 0:
            time.sleep(d)


B = Bucket(RPM)
_usage_cache = {"t": 0, "v": None}


def usage(force=False):
    with _lock:
        if not force and _usage_cache["v"] and time.time() - _usage_cache["t"] < 15:
            return _usage_cache["v"]
    for a in range(20):
        try:
            B.take()
            r, _, _ = w.call("GET", "/api/v1/won/usage?days=7", tag="usage")
            with _lock:
                _usage_cache.update(t=time.time(), v=r)
            return r
        except w.WosError as e:
            if e.status == 429:
                time.sleep(20)
                continue
            raise
    raise RuntimeError("usage unavailable")


def est_cents(tl):
    chars = sum(len(c) for _, _, c, _ in tl)
    return (chars / CPT / 1e6 * 500 + len(tl) * 0.01) * 1.05


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _terminal_pause(qid, store, si, ti, idem, content, err):
    """First failed write stops everything and leaves a recovery marker that blocks ingest and retrieval."""
    _stop.set()
    STOP_P.touch()
    rec = {"t": time.time(), "question_id": qid, "store": store, "session_index": si, "turn_index": ti,
           "idempotency_key": idem, "content_sha256": hashlib.sha256(content.encode()).hexdigest(), "error": err[:500]}
    with _lock:
        p = RES / "RECOVERY_REQUIRED.json"
        cur = json.load(open(p)) if p.exists() else {"reason": "round 8d resume: write failed or outcome unknown",
                                                       "events": []}
        cur.setdefault("events", []).append(rec)
        p.write_text(json.dumps(cur, indent=2) + "\n")


def one(qid, store):
    e = BY[qid]
    tl = turns_of(e)
    est = est_cents(tl)
    with _lock:
        if _stop.is_set():
            return
    u0 = usage(force=True)
    with _lock:
        committed = sum(_inflight.values())
        if u0["balance_cents"] - committed - est < RESERVE_CENTS:
            log(f"BUDGET STOP before {qid}: balance {u0['balance_cents']:.2f}c, in flight {committed:.2f}c, est {est:.2f}c")
            _stop.set()
            return
        _inflight[qid] = est
    try:
        try:
            B.take()
            w.call("POST", "/api/v1/memory/collection", {"user_id": store}, tag="create")
        except w.WosError as ex:
            if ex.status != 409:
                raise
        t0, fails, lat, failed = time.time(), 0, [], []
        aborted = False
        for n, (si, ti, c, md) in enumerate(tl):
            if _stop.is_set():
                aborted = True
                failed.append(["aborted_at_turn", n])
                fails += len(tl) - n
                log(f"  abort {store} at turn {n}/{len(tl)}: stop set")
                break
            idem = f"r8d-{IDEM_GEN}-" + hashlib.sha256(f"{store}|{si}|{ti}|{c}".encode()).hexdigest()[:40]
            B.take()
            try:
                _, dt, _ = w.call("POST", "/api/v1/memory/store", {"user_id": store, "content": c, "metadata": md},
                                  tag=f"store:{store}", idem=idem, write=True)
                lat.append(dt)
            except w.UnknownOutcome as ex:
                fails += 1
                failed.append([si, ti])
                log(f"  UNKNOWN OUTCOME {store} s{si} t{ti}: {ex}; terminal pause")
                _terminal_pause(qid, store, si, ti, idem, c, str(ex))
                aborted = True
                fails += len(tl) - n - 1
                break
            except w.WosError as ex:
                fails += 1
                failed.append([si, ti])
                log(f"  fail {store} s{si} t{ti}: {ex}")
                if ex.status == 402:
                    log("402: balance or cap reached; stopping all")
                    _stop.set()
                    STOP_P.touch()
                    (RES / "HIT_402").write_text(str(ex)[:500])
                    return
                # any other refusal (store full, maintenance, 4xx): pause, never skip
                _terminal_pause(qid, store, si, ti, idem, c, str(ex))
                aborted = True
                fails += len(tl) - n - 1
                break
            except Exception as ex:  # noqa: BLE001
                fails += 1
                failed.append([si, ti])
                log(f"  netfail {store} s{si} t{ti}: {ex!r}; terminal pause")
                _terminal_pause(qid, store, si, ti, idem, c, repr(ex))
                aborted = True
                fails += len(tl) - n - 1
                break
        el = time.time() - t0
        B.take()
        st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": store}, tag="stats")
        rec = {"question_id": qid, "aborted": aborted, "idem_gen": IDEM_GEN, "type": e["question_type"], "store": store, "turns": len(tl),
               "chars": sum(len(c) for _, _, c, _ in tl), "fails": fails, "failed": failed, "secs": round(el, 1),
               "store_p50_s": round(sorted(lat)[len(lat) // 2], 3) if lat else None, "est_cents": round(est, 2),
               "balance_before_cents": u0["balance_cents"], "stats": st, "t_done": time.time()}
        with _lock, open(LED_P, "a") as f:
            f.write(json.dumps(rec) + "\n")
        log(f"done {qid} {store} {e['question_type']} turns={len(tl)} fails={fails} {el/60:.1f}min")
    finally:
        with _lock:
            _inflight.pop(qid, None)


def main(workers=4):
    if (RES / "RECOVERY_REQUIRED.json").exists():
        raise RuntimeError("Unresolved vendor write outcomes: reconcile RECOVERY_REQUIRED.json before resuming")
    pilot = json.load(open(RES / "pilot_stores.json"))
    smap = json.load(open(SMAP_P)) if SMAP_P.exists() else dict(pilot)
    ledger = [json.loads(l) for l in open(LED_P)] if LED_P.exists() else []
    done = {r["question_id"] for r in ledger if r["fails"] == 0}
    done |= set(pilot)  # pilot stores already fully ingested (results/pilot_ingest.jsonl)
    order = [e["question_id"] for t in PRIORITY for e in D if e["question_type"] == t]
    assert len(order) == 500 and len(set(order)) == 500
    for qid in order:
        if qid not in smap:
            smap[qid] = f"r8d-q{len(smap) + 1:03d}"
    json.dump(smap, open(SMAP_P, "w"), indent=1)
    todo = [q for q in order if q not in done]
    # Preflight: every store still to ingest must be absent (404) or empty, so no partial store is reused.
    for q in todo:
        try:
            B.take()
            st, _, _ = w.call("POST", "/api/v1/memory/stats", {"user_id": smap[q]}, tag="preflight", retries=2)
        except w.WosError as ex:
            if ex.status == 404:
                continue
            raise
        if st.get("total_memories", 0) or st.get("short_term_turns", 0):
            raise RuntimeError(f"preflight: {smap[q]} ({q}) is not empty: {st}; refusing to resume")
    log(f"todo {len(todo)} questions, workers {workers}, rpm {RPM}, reserve {RESERVE_CENTS}c")
    u = usage(force=True)
    log(f"balance {u['balance_cents']:.2f}c")

    def guarded(q):
        if _stop.is_set() or STOP_P.exists():
            _stop.set()
            return
        try:
            one(q, smap[q])
        except Exception as ex:  # noqa: BLE001
            log(f"ERROR {q}: {ex!r}")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(guarded, todo))
    u = usage(force=True)
    log(f"FINISHED. balance {u['balance_cents']:.2f}c stop={_stop.is_set()}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 4)
