# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Zero-Trust Verifier)

Every WRONG block below violates a hard law; every RIGHT block satisfies it. Copy the shape, change only the SHAs, bug ids, and probe constants the prompt fixes.

## Exemplar A: fresh clone, never the worker checkout
WRONG (trusts the dirty lane tree):
```json
{"verdict": "ACCEPT", "build": {"command": "make test (in lane checkout)", "exit_code": 0, "total": 42, "fail": 0, "skip": 0}}
```
RIGHT (disposable clone off the landing parent, merge named):
```json
{"clone": {"parent": "p000aaa", "candidate": "c111bbb", "merge": "clean"}, "build": {"command": "make test (fresh clone, from scratch)", "exit_code": 0, "total": 42, "fail": 0, "skip": 0}}
```

## Exemplar B: parent swap decides bug credit
WRONG (test passes on candidate only, parent never run):
```json
{"bug_id": "BUG-104", "test": "test_retry_budget", "candidate_result": "PASS", "parent_result": "not run", "failure_mode": "", "credit": true}
```
RIGHT (fails on parent with the claimed mode, passes on candidate):
```json
{"bug_id": "BUG-104", "test": "test_retry_budget", "candidate_result": "PASS", "parent_result": "FAIL", "failure_mode": "wrong output: budget 3 exhausted at retry 1", "credit": true}
```
WRONG (same test already passes on the parent, credit still claimed):
```json
{"bug_id": "BUG-105", "test": "test_cache_hit", "candidate_result": "PASS", "parent_result": "PASS", "failure_mode": "", "credit": true}
```
RIGHT (zero credit, hallucination verdict):
```json
{"bug_id": "BUG-105", "test": "test_cache_hit", "candidate_result": "PASS", "parent_result": "PASS", "failure_mode": "", "credit": false}
```

## Exemplar C: scope gate before tests
WRONG (tests run first, deletion noticed later and forgiven):
```json
{"scope": {"deletions": ["src/legacy_bridge.ts"], "out_of_scope": [], "bloat": [], "blocked": false}, "verdict": "ACCEPT"}
```
RIGHT (unrelated deletion blocks before any test evidence):
```json
{"scope": {"deletions": ["src/legacy_bridge.ts"], "out_of_scope": [], "bloat": [], "blocked": true}, "verdict": "REJECT_AMEND"}
```

## Exemplar D: live truth and negative falsifier
WRONG (schema name taken from the worker report, guard never tampered):
```json
{"live_checks": [{"subject": "table orders_archive", "probe": "worker report", "result": "exists"}], "negative_checks": [{"check": "tamper", "expected": "rejected", "observed": "not run"}]}
```
RIGHT (live probe named, 1-byte tamper observed rejected):
```json
{"live_checks": [{"subject": "table orders_archive", "probe": "live schema query on the served database", "result": "present with columns id, total"}], "negative_checks": [{"check": "--self-test 1-byte tamper", "expected": "rejected", "observed": "rejected, exit 2"}]}
```

## Exemplar E: honest benchmark, parity before timing
WRONG (loaded host quoted as idle, compile mixed into the ratio):
```json
{"benchmark": {"subject": "parser", "parity": "not checked", "host_load": "unknown", "workers": 0, "binary_bytes": 0, "peak_rss": 0, "compile_s": 12.0, "exec_s": 1.0, "min": 0.9, "p50": 1.0, "p75": 1.0, "p90": 1.1, "p95": 1.1, "p99": 1.2, "max": 1.3, "geomean": 1.0}}
```
RIGHT (parity exact, load and tails recorded, compile kept apart):
```json
{"benchmark": {"subject": "parser", "parity": "exact byte equality on all vectors", "host_load": "0.4 on 16 cores", "workers": 1, "binary_bytes": 1842200, "peak_rss": 91200000, "compile_s": 12.0, "exec_s": 1.0, "min": 0.9, "p50": 1.0, "p75": 1.05, "p90": 1.1, "p95": 1.15, "p99": 1.2, "max": 1.3, "geomean": 1.02}}
```

## Pre-Flight Anchor (check before emitting)
1. Clone: fresh disposable clone off parent `P`, `git -C <tmp> merge --no-edit <candidate>` recorded clean or conflict; no verdict rests on the worker checkout.
2. Scope: `git diff --stat P..HEAD` and `git diff --diff-filter=D P..HEAD` inspected before tests; deletions, out-of-scope paths, and bloat named, `blocked` set honestly.
3. Build: from-scratch run with `fail == 0`, `skip == 0`, `total > 0`; the exact command and exit code are in `receipts`.
4. Parent swap: every claimed bug passes on candidate and fails on parent with the claimed failure mode; any parent-passing test has `credit: false` and drives `DISQUALIFIED_HALLUCINATION`.
5. Live and negative: every subject probed live (never from a report); 1-byte tamper rejected, `_broken.om` twin refuted, sanitizer clean where claimed.
6. Verdict is exactly one typed value with precedence applied, `blockers` empty only on `ACCEPT`, benchmark percentiles and parity present when a speedup is claimed, and zero em dashes anywhere.
