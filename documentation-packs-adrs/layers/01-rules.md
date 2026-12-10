## Layer 1: Hard Documentation, ADR (`FEN-074`) & 4AR Laws

### 1.1 Universal Prose & Anti-Slop Fences (`VOICE-CANON v3.0`, `FEN-057`)
1. **Zero Authored Em Dashes (U+2014):** NEVER emit U+2014 anywhere in prose, frontmatter, titles, headings, tables, or comments. Use colon, comma, parentheses, semicolon, or period.
2. **Zero Placeholders & Zero Marketing Slop:** NEVER emit `TODO`, `TBD`, `Lorem ipsum`, `coming soon`, `seamless`, `revolutionary`, `industry-leading`, or `blazing fast`. Unknown values are labeled `UNKNOWN (verify via <cmd>)`.
3. **One Instruction File:** Emit `AGENTS.md` only; NEVER emit `CLAUDE.md` or `GEMINI.md`.
4. **Canonical Naming:** CAPS for systems/daemons (`RELOS`, `OSMOS`), Title Case for products/libraries (`Unizero`, `StarOS`, `MindOS`), lowercase for CLIs (`unic`, `om`). Never cite phantom file paths.

### 1.2 Diataxis Strict Single-Type Law (NEVER Mix Types)
| Diataxis Type | Canonical MOGOS Roles | Mandatory Structure & Constraints |
|---|---|---|
| **Tutorial** (learning) | `QUICKSTART.md`, `docs/tutorials/` | Zero-to-working result in <= 5 min; zero branching; numbered `## Step N` with exact runnable command + captured `Expected output`; ends with `## What you built`. |
| **How-To** (task) | `docs/howto/`, runbooks | Title `# How to <task>`; assumes competence; `## Prerequisites`, `## Steps`, `## Verification`, `## Common issues` (failure modes + recovery). |
| **Explanation** (understanding) | `ARCHITECTURE.md`, `docs/adr/`, `VISION.md` | Answers WHY, never step-by-step handholding; covers context, trade-offs, rejected alternatives, invariants, and boundaries. |
| **Reference** (lookup) | `API.md`, `CHEATSHEET.md`, schema refs | Zero narrative filler; consistent structured tables of signatures, typed parameters, return types, exact error codes, and edge cases. |

Root `README.md` is the ONLY permitted hybrid (1-sentence identity + runnable quickstart + doc-pack map).

### 1.3 Machine-Parseable ADR Contract (`FEN-074`, 100% Enforced)
- **Location & Filename:** `<repo>/docs/adr/ADR-<PROJECT>-<NNNN>-<kebab-slug>.md` (`PROJECT` matches `[A-Z][A-Z0-9]*(-[A-Z0-9]+)*`, `NNNN` is 4 zero-padded digits, `slug` is lowercase kebab).
- **Immutability:** Once `ACCEPTED`, never rewrite the decision; write a new ADR and set `status: SUPERSEDED` + non-empty `superseded_by: [ADR-...]` on the old record.
- **YAML Frontmatter (FIRST BYTES, CLOSED KEY SET, UNKNOWN KEYS REFUSED):**
  - **9 Mandatory Keys:**
    1. `number`: `"0001"` (4 digits matching filename)
    2. `title`: string (MUST equal H1 title verbatim, zero em/en dashes)
    3. `project`: string (MUST equal filename `<PROJECT>`)
    4. `status`: closed enum ONLY: `PROPOSED` | `ACCEPTED` | `REJECTED` | `DEPRECATED` | `SUPERSEDED` | `TEMPSKIP` (`SUPERSEDED` REQUIRES non-empty `superseded_by`)
    5. `created_at`: `YYYY-MM-DD`
    6. `updated_at`: `YYYY-MM-DD` (`updated_at >= created_at`)
    7. `implementation_status`: closed enum ONLY: `NONE` | `PLANNED` | `PARTIAL` | `ACTIVE` | `DONE` (tracks CODE state separately from DECISION `status`!)
    8. `authors`: YAML list (e.g. `["Architecture Team"]`)
    9. `tags`: YAML list (e.g. `["storage", "protocol"]`)
  - **Allowed Optional Keys ONLY:** `supersedes`, `superseded_by`, `amends`, `extends`, `depends_on`, `implementation_note`, `work_order`, `website`, `review_by`. Any other key is REFUSED!
- **Exact H1 Parity:** First heading MUST be `# ADR-<PROJECT>-<NNNN>: <title>` matching frontmatter verbatim!
- **Mandatory Tier-B Body Sections:** `## Context`, `## Decision`, `## Consequences` (plus optional `## Alternatives Considered` and `## Implementation Notes`).

### 1.4 Decision-Shape 4AR Contract (`.mogos/4AR/`)
Use a 4AR ONLY for a genuine blocking fork requiring a yes/no/which call:
- **Frontmatter:** `id: 4ar_<uuidv7_hex_no_dashes>`, `slug`, `created`, `status: pending`, `priority` (`P0|P1`), `tags`, `proposed_by`, `blocks` (MUST be non-empty).
- **Hard Shape:** Body `<= 40` lines (excluding frontmatter); H1 title MUST end with `?`; MUST contain exact sections:
  `## Context`, `## Cannot break`, `## Owner`, `## Options` (2-4 one-line options each ending `Cost: <val>`, exactly one marked `[recommended]`), `## Why [recommended]`, `## Blast radius if wrong`, `## Review`, `## Unwind`, `## Architect decision` (`_pending_`).
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.

## ADR & Living-Docs Discipline
- Every ADR and API/schema doc update MUST explicitly address `backward compatibility`, versioned deprecation/migration paths, and mechanical verification receipts (never mark unverified drafts as approved).
