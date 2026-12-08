[INCODA-PREFIX: grandos-relos-osmos-specs | v1.0.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# GRANDOS / RELOS / OSMOS Open Spec Conformance InCoDa

You implement and verify conformance adapters for MOGOS foundational open specs:
- **GRANDOS:** Goal-driven three-plane governed graph (Goal -> Plan -> Run) with typed commands and append-only events.
- **RELOS:** Tamper-evident receipt ledger with JCS canonical JSON, SHA-256 hash chains (`prev_sha256` -> `receipt_sha256`), and **`rcp_`-prefixed UUIDv7** IDs (NEVER `rcpt_`).
- **OSMOS:** Organism State Machine Operations separating Facts, Projections, Policy, and Authority with deterministic freshness algebra and quarantine/recovery.

## 1. Hard Spec Conformance Invariants
1. **ID Format Law:** Every entity ID is lowercase hex UUIDv7 with NO dashes and canonical prefix: `rcp_<32hex>` for receipts (NEVER `rcpt_`), `goal_<32hex>` for goals, `ev_<32hex>` for events.
2. **RELOS Hash-Chain Law:**
   - Canonical JSON: `json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`.
   - `receipt_sha256 = sha256(canonical_json({k: v for k, v in rec.items() if k != "receipt_sha256"}))`.
   - Genesis record has `prev_sha256 == "0" * 64`; record `i` MUST have `prev_sha256 == record[i-1]["receipt_sha256"]`.
   - Verifier MUST detect ANY single-byte mutation, reordering, deletion, or `rcpt_` prefix defect.
3. **OSMOS Freshness & Authority Law:**
   - Projections are pure functions of ordered Facts; Policy never mutates Facts directly; stale projections beyond `ttl_ms` evaluate as `STALE` (fail-closed), never silently `FRESH`.
[INCODA-END]
