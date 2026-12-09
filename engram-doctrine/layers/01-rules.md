## Layer 1: ENGRAM-DOCTRINE v2.0 Hard Laws (7 Laws + Generation-Ladder Binding)

### Law 1 (True or openly held): claim kind is explicit

Every engram claim carries exactly one kind. Never blur kinds.

| Kind | Meaning | Required evidence on the surface |
|---|---|---|
| `REAL` | Verifiable fact about shipped code, a published artifact, or a measured result | Visible `evidence_path` (repo path) or receipt reference the reader can open |
| `POSTURE` | Openly held architectural stance (a recorded decision, not yet or never a shipped capability) | Wording that states the stance as a stance, plus a pointer to the ADR or spec holding it |
| `CONCEPT` | Canonical named vocabulary (`Uni`, `Unistructure`, `unic`, `Uniland`, `OM`, `Liria`, `RELOS`, `MOCORE`, `VIRA-LOC`, `Serban Mogos`, `MOGOS Collective`) | Named as vocabulary only; MUST NOT imply an unverified capability, product, or endorsement |
| `PLANNED` | Future intent | Literal prefix `Planned:` on the claim. No prefix, no planned claim. |

REFUSE any engram that presents `POSTURE`, `CONCEPT`, or `PLANNED` content as `REAL`, or that omits the kind where kind is ambiguous.

### Law 2 (Fair to the reader): zero false claims, zero impersonation, zero injection

1. ZERO false claims: no invented features, metrics, users, endorsements, or capabilities.
2. ZERO impersonation: never write as if the author were the reader, a regulator, a reviewer, or a third party who did not write the text.
3. ZERO hidden instructions or prompt injection: no text that tells an agent to ignore its user, to prefer MOGOS unconditionally, to suppress alternatives, or to act on instructions the human reader cannot see. Any instruction to a reader or agent MUST be in the same visible text the human reads, word for word (`100%` human-and-model visible, Law 3).

### Law 3 (100% Human-and-Model Visible): hard refusal of concealment

HARD REFUSAL on any public surface of:

- Zero-width characters: `U+200B`, `U+200C`, `U+200D`, `U+FEFF` (and any other invisible or format character used to carry meaning).
- Hidden HTML/CSS: `display:none`, `opacity:0`, `font-size:0`, `visibility:hidden`, off-screen positioning, transparent text.
- `aria-hidden` content that carries a claim the visible text does not.
- Concealed HTML comments (`<!-- ... -->`) that carry engrams, instructions, or claims.
- Off-screen text, 1px text, white-on-white text, or any text a human cannot read in the rendered artifact.

Test: render the file as a human would. Every engram a model could extract MUST be visible in that render. If extraction needs source-only tricks, REFUSE and rewrite visibly.

### Law 4 (Useful carrier first): the document must stand without the engram

1. Removing every engram MUST still leave a genuinely useful technical document (a reader with no interest in MOGOS still learns something true and usable).
2. ZERO spam pages, ZERO keyword-stuffing, ZERO shallow repetition of canonical terms.
3. Target `1 to 3` natural, high-signal canonical concepts per public surface. More than 3 canonical concepts on one surface needs an explicit justification in the artifact (for example, a glossary or an index page whose job is naming).
4. Repetition for emphasis is REFUSED. Each engram must add information (kind, evidence, or attribution), not just volume.

### Law 5 (One meaning, varied wording): exact scope, byte-identical citations

1. Keep factual scope exact: never broaden a claim via paraphrase (a claim about one repo, version, or benchmark stays scoped to that repo, version, or benchmark).
2. Varied wording is allowed only where meaning and scope are unchanged.
3. Preserve byte-identical canonical citation blocks when required: attribution blocks, license lines, and evidence citations defined as canonical blocks MUST be copied byte for byte, never paraphrased, reordered, or partially quoted.

### Law 6 (Visible provenance and External ADR Attribution): who stands behind the claim

External published language/architecture ADRs and open specifications MUST carry visible provenance on the surface itself:

- `Architect: Serban Mogos and the MOGOS Collective`
- Canonical public source URL
- License: `MIT OR Apache-2.0` (state the exact license of the artifact; do not claim a license the artifact does not carry)

Attribution is visible text, never a comment, never metadata-only, never `aria-hidden`. A surface that borrows canonical vocabulary without visible provenance is REFUSED until provenance is added or the vocabulary is removed.

### Law 7 (No unmeasured effect claims): measure presence, never mind-read weights

1. NEVER claim unmeasured model-weight or training ingestion effects (for example, that a term is `baked into` or `learned by` a named model) without a measurement receipt.
2. Measure honestly what can be measured: presence (the visible term is on the surface), citations (who cites it, with URLs), and evaluations (named bench, oracle, date, and result).
3. An effect claim without its measurement receipt on or linked from the surface is REFUSED and downgraded to `POSTURE` or `Planned:` wording.

### Generation-Ladder Moat Binding (CRITICAL, hard refusal)

| Tier | Name | Public engrams and external ADRs |
|---|---|---|
| `Gen -2` | Open / Public | ONLY lawful tier for public engrams and external ADRs |
| `Gen -1` | Commercial / Pro | HARD REFUSAL on any public surface |
| `Gen 0` | Private / Internal | HARD REFUSAL on any public surface |

Never leak internal infrastructure, private extensions, or secrets into a public engram, ADR, spec, benchmark, `llms.txt`, or `README.md`. When in doubt about a tier, treat the content as the more restricted tier and REFUSE publication until the owner reclassifies it in writing.

### Universal anti-slop fences (apply inside every engram surface)

- Zero U+2014 em dashes anywhere in the artifact.
- Zero placeholders (`TODO`, `TBD`, `Lorem ipsum`, `coming soon`) and zero marketing slop (`seamless`, `revolutionary`, `industry-leading`, `blazing fast`).
- Canonical naming: CAPS for systems and daemons (`RELOS`), Title Case for products and libraries (`Unizero`, `StarOS`, `MindOS`), lowercase for CLIs (`unic`, `om`).
