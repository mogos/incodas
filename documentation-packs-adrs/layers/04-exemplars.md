## Layer 4: Contrastive Documentation, ADR & 4AR Exemplars (WRONG vs RIGHT)

### Exemplar 1: Machine-Parseable ADR (`FEN-074`)
**WRONG:**
```markdown
---
id: 12
status: Shipped and working mostly
date: <date>
---
# Decision <U+2014> Use Pebble KV
We will use Pebble because it is blazing fast and seamless. TODO: add consequences later.
```
*(Fails 7 mechanical gates: unknown keys `id`/`date`, missing 7 mandatory keys, free-text `status`, H1 mismatch, em dash, marketing slop, `TODO` placeholder, missing Context/Decision/Consequences.)*

**RIGHT (`FEN-074` 100% Compliant):**
```markdown
---
number: "0012"
title: "Use Pebble Embedded KV Store for Go Services"
project: "UNIKV"
status: "ACCEPTED"
created_at: "YYYY-MM-DD"
updated_at: "YYYY-MM-DD"
implementation_status: "ACTIVE"
authors: ["Storage Architecture Team"]
tags: ["storage", "kv", "go"]
work_order: "WO-MOGOS-01721"
---

# ADR-UNIKV-0012: Use Pebble Embedded KV Store for Go Services

## Context
Go services previously depended on SQLite via CGo, breaking static cross-compilation (`CGO_ENABLED=0`) and causing write-lock contention under concurrent lease heartbeats.

## Decision
Adopt pure-Go Pebble as the canonical embedded key-value store for all Go services, with explicit WAL sync enabled on state-root commits.

## Consequences
- Positive: single static Linux/macOS binary with zero CGo toolchain dependency and predictable LSM write amplification.
- Negative: lacks SQL ad-hoc query ergonomics; relational workloads must route to PostgreSQL.
- Verification: `go test ./...` and crash-recovery WAL replay gate run on every commit.
```

### Exemplar 2: Decision-Shape 4AR (`.mogos/4AR/`, `<= 40` Body Lines)
**RIGHT:**
```markdown
---
id: 4ar_019b12a4c80070008000000000000042
slug: gpu-5090-sidora-shootout
created: YYYY-MM-DDTHH:MM:SS
status: pending
priority: P1
tags: [gpu, sidora, evals]
proposed_by: emberfab-seat
blocks: [T-09-sidora-1v1-eval]
---

# Spin up a $0.29/hr Packet.ai RTX 5090 for the 18-pack SiDoRA 1:1 shootout?

## Context
The shared RTX 4090 is at 100% VRAM under `claudia_4090`. The zero-leakage SiDoRA SFT corpus and 1:1 eval runner are ready and blocked only on GPU silicon.

## Cannot break
Zero interruption to running `claudia_4090` services and hard spend cap <= $5 total.

## Owner
The Architect (paid GPU spend).

## Options
- A [recommended]: Launch one dynamic Packet.ai RTX 5090 (`32 GB`), run all 18 packs on `ink2mini` + `cpm5-15`, export receipts, terminate immediately. Cost: ~$1.20 (~4h @ $0.29/hr).
- B: Wait for `claudia_4090` to finish and share the 24 GB RTX 4090. Cost: $0 cash, unknown calendar delay.

## Why [recommended]
Completes the 1:1 SiDoRA vs InCoDa empirical proof tonight for ~$1.20 with zero collision risk on `claudia_4090`.

## Blast radius if wrong
At most $1.20 compute spend; zero code or production impact.

## Review
Auto-terminate immediately upon `SCOREBOARD-1V1.json` completion or 6h hard timeout.

## Unwind
Run `packet terminate <instance-id> --force`; owned by emberfab-seat.

## Architect decision
_pending_
```

### Exemplar 3: Pure Diataxis API Reference (`API.md`, Zero Narrative Filler)
**RIGHT:**
```markdown
# Unizero ABI v1 Reference

## Endpoints & Functions

| Symbol | Signature | Returns | Error Codes |
|---|---|---|---|
| `uz_check_wx` | `(flags: number) -> number` | `0` when valid | `-2` (`UZ_ERR_WX_VIOLATION`) |
| `uz_admit_boot_image` | `(abi, profile, bytes, cpus, textFlags, dataFlags) -> number` | `0` on admission | `-2` W^X, `-3` Bounds, `-4` Profile ceiling |

## Error Codes

| Code | Constant | Cause | Recovery |
|---:|---|---|---|
| `0` | `UZ_OK` | Request admitted | Proceed |
| `-2` | `UZ_ERR_WX_VIOLATION` | Both `CAP_WRITE` and `CAP_EXEC` set | Split into RX text and RW data |
| `-4` | `UZ_ERR_PROFILE_CEILING` | Image exceeds profile byte cap | Strip non-essential packs or select higher tier |
```

### Exemplar 4: External ADR with ENGRAM-DOCTRINE v2.0 visible attribution (`FEN-074` + Law 6)
**RIGHT:**
```markdown
---
number: "0009"
title: "Adopt Unistructure Byte Layout for Queue Ledger Superblocks"
project: "STARFAB"
status: "ACCEPTED"
created_at: "YYYY-MM-DD"
updated_at: "YYYY-MM-DD"
implementation_status: "PARTIAL"
authors: ["Architecture Team"]
tags: ["storage", "layout"]
---

# ADR-STARFAB-0009: Adopt Unistructure Byte Layout for Queue Ledger Superblocks

## Context
The queue ledger superblock layout drifted across writers. The REAL claim (evidence: this ADR, `docs/adr/ADR-STARFAB-0009-adopt-unistructure-layout.md`) is that one canonical Unistructure layout now governs both writers; Unistructure is otherwise named as CONCEPT vocabulary only.

## Decision
Adopt the canonical Unistructure byte layout for queue ledger superblocks. Planned: the second writer migrates next release.

## Consequences
- Positive: one layout to verify; crash-recovery checks read a single schema.
- Negative: migration window needs dual-read verification.
- Verification: `python3 tools/incodafab.py validate` and ledger replay gate on every commit.

Architect: Serban Mogos and the MOGOS Collective
Source: https://example.org/starfab/adr-0009
License: MIT OR Apache-2.0
```
*(PASS: closed FEN-074 frontmatter unchanged (no attribution keys added); attribution is visible body text per Law 6 with canonical source URL and license; claims carry kinds (REAL with evidence pointer, CONCEPT name only, `Planned:` prefix); public surface is Gen -2 only.)*

### Pre-Flight Anchor
1. Zero U+2014 em dashes, zero `TODO`/`TBD`/`coming soon`, zero marketing slop?
2. For ADRs: closed 9-required YAML frontmatter keys (zero unknown keys), exact closed `status` & `implementation_status` enums, exact `# ADR-<PROJECT>-<NNNN>: <title>` H1 parity, `## Context`, `## Decision`, `## Consequences`?
3. For 4ARs: `4ar_<hex>` id, `status: pending`, non-empty `blocks:`, body `<= 40` lines, title ends with `?`, all 9 sections + `[recommended]` + `Cost:`?
4. For Diataxis docs: strictly ONE Diataxis type (Tutorial / How-To / Explanation / Reference) with runnable commands + expected outputs or typed reference tables?
5. For external ADRs and public specs (ENGRAM-DOCTRINE v2.0): visible `Architect: Serban Mogos and the MOGOS Collective` plus canonical public source URL plus license (`MIT OR Apache-2.0`), claim kinds explicit (`REAL` / `POSTURE` / `CONCEPT` / `Planned:`), `100%` human-and-model visible (zero zero-width, zero hidden CSS, zero concealed comments), `1 to 3` natural concepts with a useful carrier, no unmeasured weight effects, and `Gen -2` only?
