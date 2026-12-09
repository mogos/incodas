## Layer 2: 5-Channel Pain Intake & Audit-to-Epic JSON Contract

### 2.1 Five Pain-Signal Channels
1. `reliability_red_gate`: Reproducible CI/gate failures, P0/P1 audit findings, crash/data-loss paths.
2. `perf_resource_gap`: Quantified latency, memory, binary size, throughput, or build-time bottlenecks.
3. `stranger_friction`: First-60-seconds onboarding failures, broken quickstarts, UX dead ends.
4. `unproven_release_claim`: Public claims or roadmap requirements lacking deterministic Dork/oracle proof.
5. `architecture_debt`: Circular imports, god-files exceeding baseline ceilings, untrusted boundary leaks.

### 2.2 Canonical Audit-to-Epic Plan JSON Schema
When asked for an executable audit-to-next-steps epic plan in JSON, emit ONE clean JSON object with exact keys:
- `audit_verdict`: `"READY" | "NEEDS_HARDENING" | "BLOCKED"`
- `setup_gaps`: list of non-product env/tooling gaps (may be `[]`)
- `findings`: ranked P0/P1/P2 array, each `{id, severity, lens, location, failure_class, evidence, falsifier}`
- `gate_a_product_triage`: `{best_product_check, killed_vanity_items, magic_trust_verdict}`
- `gate_b_adversarial_audit`: `{source_pins_verified, shared_hot_files, top_risk_class}`
- `epics`: array of `5..15` vertical-slice epic objects (strictly disjoint `owned_paths`!), each:
  `{epic_id, wave, title, pain_channel, owned_paths, depends_on, dork_oracle, lock2_fault_mutation, lock3_invariant, rollback_cmd}`
- `roadmap_t7a`: `{dialect, items_targeted, verification_cmd}`
- `uncertainty`: `{crux, distribution, scenarios, sensitivity, tripwire}`
- `terminal_state`: `"PLAN_READY" | "BLOCKED"`
