"""Checkpoint unresolved WOS write outcomes without exporting benchmark text."""
import os
import collections
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

R = Path(os.environ["R8D"])
sys.path.insert(0, str(R / 'src'))
from pilot import BY, turns_of

ledger = [json.loads(l) for l in open(R / 'results/full_ingest.jsonl')]
pilot = json.load(open(R / 'results/pilot_stores.json'))
smap = json.load(open(R / 'results/full_stores.json'))
valid = {r['question_id'] for r in ledger if r['fails'] == 0} | set(pilot)
errors = []
for line in open(R / 'logs/inbound.jsonl'):
    r = json.loads(line)
    if r.get('status', 200) >= 400 and r.get('tag', '').startswith('store:'):
        errors.append(r)
unknown = {}
for r in errors:
    if r['status'] != 409:
        continue
    e = json.loads(r['body_head'])['error']
    if e.get('outcome') == 'unknown':
        unknown[e['idempotency_key']] = {'store': r['tag'].split(':', 1)[1], 'request_id': e['request_id']}
for qid, store in smap.items():
    if store not in {r['store'] for r in unknown.values()}:
        continue
    for si, ti, content, md in turns_of(BY[qid]):
        idem = 'r8d-' + hashlib.sha256(f'{store}|{si}|{ti}|{content}'.encode()).hexdigest()[:40]
        if idem in unknown:
            unknown[idem].update(question_id=qid, session_index=si, turn_index=ti, content_sha256=hashlib.sha256(content.encode()).hexdigest())
assert len(unknown) == 36 and all('question_id' in v for v in unknown.values())
by_type = dict(collections.Counter(BY[q]['question_type'] for q in valid))
privacy = json.load(open(R / 'results/privacy_check.json'))
rec = {
    'checkpoint_utc': datetime.now(timezone.utc).isoformat(),
    'reason': 'vendor engine 502 followed by terminal idempotency outcome unknown 409',
    'valid_complete_questions': len(valid), 'valid_by_type': by_type,
    'failed_ledger_question_ids': [r['question_id'] for r in ledger if r['fails']],
    'affected_stores': sorted({r['store'] for r in unknown.values()}),
    'unknown_writes': unknown,
    'store_error_response_counts': dict(collections.Counter(str(r['status']) for r in errors)),
    'initial_balance_cents': 30015.57, 'current_balance_cents': 5122.7355000000025,
    'full_run_credit_used_dollars': (30015.57 - 5122.7355000000025)/100,
    'funding': 'vendor-provided grant of $300 plus leftover pilot credit',
    'privacy': {k: privacy[k] for k in ('requests', 'privacy_regex_hits', 'clean')},
    'stores_retained_for_recovery': True, 'account_retained': True,
    'ingest_and_round_proxy_stopped': True,
    'resume_requires': [
        'Vendor confirms Tablet 2 engine accepts writes and any storage/maintenance problem is resolved.',
        'Reconcile all 36 ambiguous writes against original retained contents, without blind new idempotency keys.',
        'Reconcile all six partial stores and exclude the failed ledger record from completed questions.',
        'Keep pilot and 450 valid stores; never restart full ingest or silently skip failed turns.',
        'Remove RECOVERY_REQUIRED.json only after recording reconciliation evidence; STOP is also set.',
        'Do not restart original runner before addressing terminal unknown outcomes; it retries and continues on those errors.',
        'Finish all 500 ingests before WOS scoring, then publish and delete stores as originally specified.'
    ]
}
(R / 'results/RECOVERY_REQUIRED.json').write_text(json.dumps(rec, indent=2) + '\n')
text = f'''# Round 8d paused: unresolved vendor writes

Checkpoint: {rec['checkpoint_utc']}.

- Valid complete ingests: {len(valid)}/500. Type counts: {json.dumps(by_type, sort_keys=True)}.
- The extra ledger row for fca762bc / r8d-q451 has six failed turns and is NOT complete.
- Six partial stores, r8d-q451 through r8d-q456, have 36 writes with unknown outcomes.
- First errors: HTTP 502 on 2026-12-12 at approximately 03:21 ET. Retries returned HTTP 409, outcome unknown.
- Read-only ping, /health, stats and list respond. Those checks do not prove writes are safe.
- Initial full-run balance: $300.1557. Current: $51.227355. Full-run balance decrease: $248.928345.
- Funding was a vendor-provided $300 grant, plus remaining free pilot credit. Nothing was paid.
- Strict whole-log privacy audit: {privacy['requests']:,} requests, clean. All {privacy['privacy_regex_hits']} regex hits are verbatim public LME-S; zero unexplained hits and zero non-LME fields.
- Ingest PID 58578, its caffeinate child, and the round's proxy PID 71738 on port 8896 are stopped.
- All WOS stores and the account are retained for recovery. They are not yet deleted because the run is incomplete.
- No full WOS score, PR or main update exists. Same-run vault control is 78.0% on 500; historical vault round 6 is 79.0%.

## Resume gate

''' + '\n'.join(f'{i}. {s}' for i, s in enumerate(rec['resume_requires'], 1)) + '\n\nSee RECOVERY_REQUIRED.json for per-turn indices, idempotency keys and content hashes. These are operation identifiers, not the API credential. The credential remains only in the existing private secret file. No key is included here.\n'
(R / 'results/PAUSED.md').write_text(text)
print(json.dumps({k: v for k, v in rec.items() if k != 'unknown_writes'}, indent=2))
