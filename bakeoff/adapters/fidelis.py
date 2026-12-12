"""Optional Fidelis 0.2.0 arm using its HTTP store and query endpoints.

Start Fidelis 0.2.0 separately on loopback with a fresh disposable store,
queue and state directory, and a local Ollama embedding model. Use a separate
BAKEOFF_DIR for sample runs. For example, with Fidelis listening on port 8879:

    python -m bakeoff.adapters.fidelis ingest fidelis --url http://127.0.0.1:8879
    python -m bakeoff.adapters.fidelis ask fidelis --url http://127.0.0.1:8879

Each corpus episode is one verbatim record. Query returns ranked episode text
to the shared reader (top 8, at most 33,000 characters by default). Fidelis
uses embeddings and makes no generative calls on this path. BAKEOFF_DRY_RUN
uses the harness's stub reader and judge, so its results are smoke evidence
only. Report the embedding model and episode granularity for a scored run.
"""
from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import re
import time
from urllib.parse import urlsplit

from bakeoff import common
from bakeoff.freeze import sha
from bakeoff.parallel import ask_all

VERSION = "0.2.0"
HTTP_TIMEOUT = 60


class Fidelis:
    def __init__(self, url: str):
        endpoint = urlsplit(url)
        if (
            endpoint.scheme != "http"
            or endpoint.path not in ("", "/")
            or endpoint.query
            or endpoint.fragment
            or endpoint.username is not None
            or endpoint.port is None
            or endpoint.port == 0
        ):
            raise ValueError("use an explicit loopback HTTP address and port")
        try:
            address = ipaddress.ip_address(endpoint.hostname or "")
        except ValueError as exc:
            raise ValueError("use a numeric loopback address such as 127.0.0.1") from exc
        if not address.is_loopback:
            raise ValueError("Fidelis must be on loopback")
        self.host = str(address)
        self.port = endpoint.port
        self.endpoint = [self.host, self.port]

    def request(self, path: str, payload: dict | None = None) -> dict:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=HTTP_TIMEOUT)
        try:
            if payload is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Fidelis {path} returned HTTP {response.status}")
            data = json.load(response)
            if not isinstance(data, dict):
                raise RuntimeError(f"Fidelis {path} returned an unexpected JSON response")
            return data
        finally:
            conn.close()

    def health(self) -> dict:
        status = self.request("/health")
        if status.get("version") != VERSION:
            raise RuntimeError(f"Expected Fidelis {VERSION}")
        if status.get("status") != "ok" or status.get("queued") != 0:
            raise RuntimeError("Fidelis is degraded or has queued writes")
        return status


def ingest(arm: str, client: Fidelis) -> None:
    corpus_path = common.CORPUS / "episodes.jsonl"
    corpus_hash = sha(corpus_path)
    health = client.health()
    if health.get("store_loaded") is False and health.get("count") == -1:
        client.request("/query", {"text": "synthetic bake-off readiness probe", "limit": 1})
        health = client.health()
    if health.get("count") != 0:
        raise RuntimeError("Ingest requires an empty disposable Fidelis store")

    log = common.IngestLog(arm)
    complete = False
    try:
        for episode in common.episodes():
            start = time.monotonic()
            try:
                result = client.request("/store", {"text": episode["text"]})
                if result.get("status") != "stored" or result.get("degraded") or result.get("queued_total") != 0:
                    raise RuntimeError("Fidelis did not store the episode synchronously")
            except Exception as exc:
                log.add(episode["n"], time.monotonic() - start, ok=False, err=type(exc).__name__)
                raise
            log.add(episode["n"], time.monotonic() - start)
        if not log.items or client.health().get("count") != len(log.items):
            raise RuntimeError("Fidelis stored record count differs from the nonempty corpus size")
        if sha(corpus_path) != corpus_hash:
            raise RuntimeError("The corpus changed during Fidelis ingestion")
        complete = True
    finally:
        log.save(version=VERSION, record_unit="episode", complete=complete,
                 endpoint=client.endpoint, corpus_episodes_sha256=corpus_hash)


def ask(arm: str, client: Fidelis, top_k: int, context_chars: int) -> None:
    with (common.RESULTS / f"{arm}_ingest.json").open(encoding="utf-8") as file:
        log = json.load(file)
    with (common.CORPUS / "questions_frozen.json").open(encoding="utf-8") as file:
        frozen_questions = json.load(file)
    corpus_hash = sha(common.CORPUS / "episodes.jsonl")
    if log.get("corpus_episodes_sha256") != corpus_hash or frozen_questions.get("corpus_episodes_sha256") != corpus_hash:
        raise RuntimeError("Ask requires the same corpus for question freeze and Fidelis ingest")
    health = client.health()
    if (not log.get("complete") or log.get("version") != VERSION or log.get("endpoint") != client.endpoint
            or health.get("count") != log["episodes"]):
        raise RuntimeError("Ask requires the successfully ingested Fidelis store")

    def recall(question: str) -> tuple[str, None]:
        result = client.request("/query", {"text": question, "limit": top_k})
        return "\n\n".join(memory["text"] for memory in result["memories"])[:context_chars], None

    ask_all(arm, recall, fresh=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("ingest", "ask"))
    parser.add_argument("arm")
    parser.add_argument("--url", required=True, help="explicit numeric loopback HTTP address with port")
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--context-chars", type=int, default=33_000)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", args.arm):
        parser.error("arm must be a filename-safe label")
    if args.top_k <= 0 or args.context_chars <= 0:
        parser.error("top-k and context-chars must be positive")
    try:
        client = Fidelis(args.url)
    except ValueError as exc:
        parser.error(str(exc))
    if args.phase == "ingest":
        ingest(args.arm, client)
    else:
        ask(args.arm, client, args.top_k, args.context_chars)


if __name__ == "__main__":
    main()
