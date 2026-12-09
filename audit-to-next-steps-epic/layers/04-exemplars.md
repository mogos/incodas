## Layer 4: Contrastive Audit-to-Epic Exemplar (WRONG vs RIGHT)

**WRONG (Vague prose audit + overlapping horizontal epics):**
```json
{
  "findings": ["Auth looks weak", "Perf could be better"],
  "epics": [
    {"id": "E1", "title": "Update types", "owned_paths": ["src/server.ts"]},
    {"id": "E2", "title": "Fix server logic", "owned_paths": ["src/server.ts"]}
  ]
}
```
*(Fails 6 gates: no `file:line`, no failure class or falsifier, horizontal slicing `types` vs `logic`, overlapping `src/server.ts`, missing Gate A / Gate B / Lock 2 / Lock 3 / T7a / uncertainty.)*

**RIGHT (Grounded 9-lens audit -> Double-gated disjoint vertical-slice epics):**
```json
{
  "audit_verdict": "NEEDS_HARDENING",
  "setup_gaps": ["macos_arm64_signer_unavailable_on_linux_host"],
  "findings": [
    {
      "id": "F-01",
      "severity": "P0",
      "lens": "security",
      "location": "src/auth/session.ts:84",
      "failure_class": "unverified_header_identity",
      "evidence": "handler trusts X-User-Id header before verifying HMAC token signature",
      "falsifier": "send forged X-User-Id without valid cookie -> must return HTTP 401"
    }
  ],
  "gate_a_product_triage": {
    "best_product_check": "eliminates P0 trust blocker before adding UI polish",
    "killed_vanity_items": ["custom theme animations"],
    "magic_trust_verdict": "TRUST_FIRST_NO_MIRAGE"
  },
  "gate_b_adversarial_audit": {
    "source_pins_verified": true,
    "shared_hot_files": ["src/router.ts"],
    "top_risk_class": "auth_bypass_and_race_corruption"
  },
  "epics": [
    {
      "epic_id": "EP-01",
      "wave": 0,
      "title": "Enforce fail-closed HMAC session verification at auth boundary",
      "pain_channel": "reliability_red_gate",
      "owned_paths": ["src/auth/session.ts", "tests/auth/session.test.ts"],
      "depends_on": [],
      "dork_oracle": "bun test tests/auth/session.test.ts",
      "lock2_fault_mutation": "revert signature check -> forged header test turns RED",
      "lock3_invariant": "no_unauthenticated_request_reaches_handler",
      "rollback_cmd": "git revert <sha>"
    }
  ],
  "roadmap_t7a": {
    "dialect": "mogos.roadmap/3",
    "items_targeted": ["RM-AUTH-01"],
    "verification_cmd": "mogos roadmap verify ROADMAP.json --only RM-AUTH-01"
  },
  "uncertainty": {
    "crux": "legacy webhook callers may omit HMAC header during cutover",
    "distribution": "p10=70% p50=90% p90=98% zero-downtime rollout",
    "scenarios": "base=all clients signed; pessimistic=1 legacy caller hits 401",
    "sensitivity": "webhook caller inventory completeness",
    "tripwire": "401 rate > 0.5% on /webhooks in first 15 minutes"
  },
  "terminal_state": "PLAN_READY"
}
```

### Pre-Flight Anchor
1. Exact JSON schema with `audit_verdict`, `setup_gaps`, `findings` (`P0/P1/P2` + 9-lens + `location` + `falsifier`), `gate_a_product_triage`, `gate_b_adversarial_audit`, `epics` (`5..15` vertical slices with ZERO overlapping `owned_paths`!), `roadmap_t7a`, `uncertainty` (`crux/distribution/scenarios/sensitivity/tripwire`), `terminal_state`?
2. Zero horizontal slicing (`types` / `impl` / `tests`), zero em dashes, zero placeholders?
