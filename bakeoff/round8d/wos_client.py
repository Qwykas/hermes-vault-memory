"""Minimal WOS HTTP client for round 8d. Plain urllib, no vendor SDK.

Every outbound request (method, path, model header, JSON body) is appended to
logs/outbound.jsonl BEFORE it is sent, so the privacy grep sees exactly what left
the machine. The API key is read from secrets/wos_key, sent only in the X-API-Key
header, and never logged or printed. Response headers/bodies of interest go to
logs/inbound.jsonl (bodies truncated).
"""
import os
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

R = Path(os.environ["R8D"])
BASE = "https://api.wontopos.com"
OUT = R / "logs/outbound.jsonl"
INB = R / "logs/inbound.jsonl"
_lock = threading.Lock()
_KEY = (R / "secrets/wos_key").read_text().strip()


class UnknownOutcome(Exception):
    """A write whose outcome is not known (5xx, 409, timeout, network). Never retried: terminal pause."""


class WosError(Exception):
    def __init__(self, status, body, headers=None):
        super().__init__(f"HTTP {status}: {str(body)[:300]}")
        self.status, self.body, self.headers = status, body, headers or {}


def _log(path, rec):
    with _lock, open(path, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def call(method, path, body=None, model="tablet-2", tag="", timeout=120, retries=6, idem=None, write=False):
    """write=True: only 429 (refused, nothing run) is retried; anything with an unknown outcome raises
    UnknownOutcome at once (round 8d resume rule, after the 2026-12-12 502/409 incident)."""
    data = None if body is None else json.dumps(body).encode()
    hdr = {"X-API-Key": _KEY, "X-WOS-Model": model, "Content-Type": "application/json",
           "User-Agent": "bakeoff-r8d/1.0"}
    if idem:
        hdr["Idempotency-Key"] = idem
    _log(OUT, {"t": time.time(), "tag": tag, "method": method, "path": path, "model": model, "body": body})
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdr)
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                h = {k: v for k, v in r.headers.items() if k.lower().startswith(("x-wos", "x-ratelimit", "x-request"))}
                dt = time.time() - t0
                _log(INB, {"t": time.time(), "tag": tag, "path": path, "status": r.status, "secs": round(dt, 3),
                           "headers": h, "bytes": len(raw), "body_head": raw[:400]})
                return (json.loads(raw) if raw else {}), dt, h
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            _log(INB, {"t": time.time(), "tag": tag, "path": path, "status": e.code, "body_head": raw[:600],
                       "retry_after": e.headers.get("Retry-After")})
            last = WosError(e.code, raw, dict(e.headers))
            if write and e.code != 429:
                if e.code >= 500 or e.code == 409:
                    raise UnknownOutcome(f"HTTP {e.code}: {raw[:300]}") from last
                raise last
            if e.code in (429, 503, 502, 504, 409) or (e.code >= 500):
                ra = e.headers.get("Retry-After")
                time.sleep(float(ra) if ra and ra.replace(".", "").isdigit() else 3 * (attempt + 1))
                continue
            raise last
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if write:
                _log(INB, {"t": time.time(), "tag": tag, "path": path, "status": -1, "body_head": repr(e)[:300]})
                raise UnknownOutcome(f"network: {e!r}") from e
            last = e
            time.sleep(3 * (attempt + 1))
    raise last
