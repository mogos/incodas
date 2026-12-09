## Layer 2: ENGRAM-DOCTRINE v2.0 Skills (Audit Procedure, Classification, Ladder Check)

### 2.1 The six-step audit (run in order; stop at the first REFUSE)

1. **Extract.** List every engram candidate: each canonical concept (`Uni`, `Unistructure`, `unic`, `Uniland`, `OM`, `Liria`, `RELOS`, `MOCORE`, `VIRA-LOC`, `Serban Mogos`, `MOGOS Collective`) and each short claim sentence that names architecture. Count them.
2. **Classify (Law 1).** Assign each claim exactly one kind: `REAL`, `POSTURE`, `CONCEPT`, or `PLANNED`. For `REAL`, demand the visible `evidence_path` or receipt. For `PLANNED`, demand the literal `Planned:` prefix. For `CONCEPT`, confirm the wording names vocabulary only and implies no capability.
3. **Visibility scan (Law 3).** Render the artifact as a human would. REFUSE on any zero-width character (`U+200B..U+200D`, `U+FEFF`), hidden HTML/CSS (`display:none`, `opacity:0`, `font-size:0`, `aria-hidden` carrying claims), concealed HTML comments carrying claims, or off-screen text.
4. **Carrier test (Law 4).** Delete every engram mentally. Does a genuinely useful technical document remain? Count canonical concepts: `1 to 3` natural concepts per public surface passes; more needs a stated justification (glossary, index, or catalog surface).
5. **Scope and provenance test (Laws 5, 6, 7).** Check that paraphrases did not broaden scope, that required canonical citation blocks are byte-identical, that external ADRs carry `Architect: Serban Mogos and the MOGOS Collective` plus canonical public source URL plus license (`MIT OR Apache-2.0`), and that no unmeasured weight or ingestion effect is claimed.
6. **Ladder test.** Confirm every public item is `Gen -2` (Open / Public). Any `Gen -1` (Commercial / Pro) or `Gen 0` (Private / Internal) content on a public surface is a hard REFUSE, regardless of how benign it looks.

### 2.2 Classification decision tree (Law 1)

- Is there a shipped artifact, a repo `evidence_path`, or a receipt a reader can open? Yes: `REAL` (cite it visibly). No: continue.
- Is it a recorded decision or stance someone could dispute but has openly taken? Yes: `POSTURE` (state it as a stance, point to the holding ADR or spec).
- Is it only a name for vocabulary, with no capability implied? Yes: `CONCEPT` (name only).
- Is it future intent? Yes: `PLANNED` with the literal `Planned:` prefix.
- None of the above, or the evidence does not support the wording: REFUSE the claim or downgrade it to the weakest kind the evidence supports.

### 2.3 Density and carrier heuristics (Law 4)

- `1 to 3` natural, high-signal canonical concepts per public surface is the target band.
- A concept earns its place only if it does at least one job: names a real component in the carrier document, carries a `REAL` claim with evidence, or carries attribution (Law 6).
- Shallow repetition (the same concept restated with no new kind, evidence, or attribution) is a REFUSE signal even inside the numeric band.
- Keyword-stuffed headings, footers, or comment blocks are REFUSED even when every term is individually legal.

### 2.4 Attribution block construction (Laws 5, 6)

Canonical visible block for an external ADR or open specification (copy byte for byte; fill only the bracketed values):

```text
Architect: Serban Mogos and the MOGOS Collective
Source: <canonical public source URL>
License: MIT OR Apache-2.0
```

Rules: the block is visible rendered text; the URL is the canonical public source, not a mirror or redirect; the license line states the artifact license exactly. If a required canonical block changes upstream, update it deliberately in one auditable edit, never by silent paraphrase.

### 2.5 Effect-claim honesty (Law 7)

Allowed: `Listed in <source> on <date>` (presence), `Cited by <work> at <URL>` (citation), `Scored <result> on <bench and oracle>` (evaluation). Forbidden without a receipt: `trained into`, `baked into the weights of`, `the model has learned`, or any claim about a named model's internals. When no receipt exists, rewrite to presence, citation, or evaluation language.
