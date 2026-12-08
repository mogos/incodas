# InCoDa Specification (`mogos.incoda/2` - Compressed Skill+Tool+Rule+Script CachePack)

**InCoDa** (**In-Context Adaptation**, plural **Incodas**) is the MOGOS Collective's canonical format for immutable, byte-0 KV-cache-pinned cognitive adaptation packs (up to **`15,000` tokens**) that compress **Persona Induction + Hard Rules + Skills + Tool/CLI Cheatsheets + Inline Micro-Scripts + Many-Shot Contrastive Exemplars** into ONE continuous file pinned at the top of an agent's context window.

While the agent loops for tens or hundreds of turns on top of `[INCODA-END]`, the byte-0 prefix remains **100% immutable and uncompacted**, locking `96%-99%` KV-cache hit rates (near-zero marginal billed TPM) while overriding weak pretraining priors with domain mastery.

---

## 1. Scientific Grounding (In-Context Learning Literature)

`mogos.incoda/2` translates six empirical findings from peer-reviewed ICL and systems literature directly into mechanical pack layout:

1. **Many-Shot In-Context Learning (Agarwal et al., 2024):** Scaling from 2-3 examples to rich many-shot demonstrations (5K-15K tokens) yields log-linear accuracy improvements and overrides strong pretraining habits (e.g., standard JS/TS vs strict `.uni.ts`, flat hyphenated folders vs nested hierarchical trees). **Verified Many-Shot ICL** (using ONLY oracle-verified exemplars) matches or approaches fine-tuning on specialized formal/coding domains.
2. **Lost in the Middle / U-Shaped Attention Curve (Liu et al., TACL 2024):** Attention is strongest at the **start (byte 0)** and **end (right before the task)** of long contexts and weakest in the middle. `mogos.incoda/2` places **Persona Induction + Hard Refusal Rules at Byte 0**, **Structured Skills & Tool Tables in the Middle**, and **Worked Contrastive Exemplars + a 5-line Pre-Flight Anchor right before `[INCODA-END]`**.
3. **Contrastive / Negative Few-Shot Demonstrations (Chia et al., 2023; Min et al., 2022):** Pairing real `WRONG` failure examples (exact error code/anti-pattern) directly beside `RIGHT` minimal fixes eliminates recurring pretraining failure modes far faster than positive-only prose.
4. **Operational Persona Induction (Salewski et al., NeurIPS 2023; MOGOS `persona-architect`):** Generic "you are an expert" fluff adds little; **structured operational persona induction** (exact domain worldview, refusal posture, failure-mode vocabulary, output ritual) placed at byte 0 locks decision framing across long loops.
5. **Prefix-Shared KV-Cache Economics (Gim et al., MLSys 2024; Zheng et al., NeurIPS 2024):** Pinning an immutable `10K-15K` token CachePack at byte 0 with sticky `prompt_cache_key` amortizes prompt ingestion across 50-500 turns (`96%-99%` cache hit rate, `20x-30x` billed-TPM compression on Meta Muse / cached providers). A single dynamic byte (timestamp, UUID, lane ID) above `[INCODA-END]` destroys cache reuse and is hard-refused.
6. **Reflective Evolutionary Optimization (Khattab et al. DSPy / MIPROv2 2024; GEPA 2025):** `IncodaFab` evolves packs strictly from **real mechanical oracle failure traces** on `bench/dev.jsonl` and promotes ONLY when the **sealed `bench/unseen.jsonl` holdout** improves or holds above floor (`>= +5pp` lift or `>= 93%` unseen pass).

---

## 2. Pack Tiers & Token Ceilings

| Tier | Token Ceiling | Max Bytes | Intended Use |
|---|---:|---:|---|
| `micro` | `<= 2,500` | `10,000` | Narrow syntax/rule booster (single oracle or fast ballast prompt) |
| `standard` | `<= 8,000` | `32,000` | Full domain pack (persona + rules + compressed skill + tools + 4-8 exemplars) |
| `full` | **`<= 15,000`** | **`60,000`** | Complete Starpack-grade CachePack (repomix-compiled persona + rules + skills + CLI/scripts + many-shot contrastive bank) |

---

## 3. Canonical 5-Layer CachePack Architecture (`layers/` -> compiled `INCODA.md`)

A `mogos.incoda/2` pack MAY author modular source files under `<slug>/layers/` and compile them deterministically into one continuous `INCODA.md` via `python3 tools/incodafab.py pack --slug <slug>`:

```text
00-CORE/incodas/
  README.md
  SPEC.md
  CATALOG.json
  gate.sh
  tools/
    incodafab.py
  <slug>/
    INCODA.md               # Compiled single-file byte-0 immutable CachePack (<= 15,000 tok)
    manifest.json           # Typed mogos.incoda/2 (or /1) metadata + byte0_sha256 + A/B metrics
    layers/                 # Optional modular sources compiled into INCODA.md (repomix-style)
      00-persona.md         # Layer 0 (Byte 0 peak): Operational Persona Induction & Output Ritual
      01-rules.md           # Layer 1 (Early peak): Hard Refusal Laws & WRONG -> RIGHT Traps
      02-skills.md          # Layer 2 (Middle): Compressed Operational Skills & Decision Trees
      03-tools-scripts.md   # Layer 3 (Middle): CLI Cheatsheet, Gate Commands & Inline Micro-Scripts
      04-exemplars.md       # Layer 4 (End peak): Many-Shot Golden + Contrastive Exemplars + 5-Line Anchor
    bench/
      dev.jsonl             # Development oracle tasks used by IncodaFab hill-climber
      unseen.jsonl          # Sealed unseen holdout tasks (NEVER shown to hill-climber)
    EVAL-RECEIPT.json       # Latest paired A/B mechanical receipt
```

---

## 4. Hard Mechanical Laws (Enforced by `gate.sh`)

1. **Exact Wrapper Fences:** Line 1 MUST start with `[INCODA-PREFIX: <slug> | v<semver> | ...]` and the final line MUST be `[INCODA-END]`.
2. **Tiered Token Budget:** `est_tokens <= token_budget` (max `15,000` for `full`, `8,000` for `standard`, `2,500` for `micro`).
3. **Zero Cache-Busting Entropy:** Zero ISO timestamps, zero UUIDs, zero hostnames, zero `/data/.worktrees/` or `/data/tmp/` paths inside `INCODA.md`.
4. **Zero U+2014 Em Dashes:** Hard-refused across `INCODA.md`, `layers/*.md`, `manifest.json`, and `bench/*.jsonl`.
5. **Cryptographic Pinning:** `manifest.json` `byte0_sha256` MUST match exact SHA-256 of `INCODA.md`.
6. **100% OPEN & Cleanroom:** `visibility: "open_cleanroom"`, `license: "Apache-2.0"` or `"MIT"`.
7. **Paired A/B Promotion Law:** Every mutation from `incodafab.py climb` must strictly improve `bench/dev.jsonl` AND hold/improve `bench/unseen.jsonl` (`>= +5pp` lift over baseline OR `>= 93%` unseen pass).
