# InCoDa Specification (`mogos.incoda/1`)

**InCoDa** (**In-Context Adaptation**, plural **Incodas**) is the MOGOS Collective's canonical format for immutable, byte-0 KV-cache-pinned domain adaptation packs that raise frontier and sub-10B model pass rates on specialized languages, compilers, protocols, design systems, and verification workflows without weight updates.

## 1. Core Concept: Why Incodas Exist

- **SiLoRAs** adapt model weights (LoRA / DoRA adapters).
- **Graders** mechanically score outputs (deterministic Dork / DORAK oracles).
- **Incodas** adapt model behavior **in-context at byte 0** with `>= 95%` KV-cache reuse across thousands of turns and lanes, turning a general model (e.g., `meta-muse/muse-ember-1.1`) into an instant domain specialist with zero training wait and zero extra billed TPM on cached turns.

## 2. Canonical Directory Layout (`mogos/incodas` == `00-CORE/incodas`)

Each Incoda lives in its own lowercase kebab-case subfolder:

```text
00-CORE/incodas/
  README.md
  SPEC.md
  CATALOG.json
  gate.sh
  tools/
    incodafab.py
  <slug>/
    INCODA.md            # Immutable byte-0 adaptation payload (<= 2,500 tokens)
    manifest.json        # Typed mogos.incoda/1 metadata & verified A/B metrics
    bench/
      dev.jsonl          # Development tasks used by IncodaFab hill-climber
      unseen.jsonl       # Sealed unseen split (NEVER shown to hill-climber!)
    EVAL-RECEIPT.json    # Optional latest paired A/B mechanical receipt
```

## 3. Hard Byte-0 Immutability Laws (Mechanically Enforced by `gate.sh`)

1. **Exact Wrapper Fences:** `INCODA.md` MUST begin on line 1-2 with `[INCODA-PREFIX: <slug> | v<semver> | IMMUTABLE | PINNED_BYTE_0]` and end with `[INCODA-END]`.
2. **Token Ceiling (`<= 2,500` tokens):** Estimated as `ceil(bytes / 4)` (or `<= 10,000` bytes). Compression Is Intelligence: every line must eliminate a real failure class, never pad prose.
3. **Zero Cache-Busting Entropy:** Zero timestamps (`YYYY-MM-DD`, ISO-8601), zero UUIDs, zero hostnames, zero lane IDs, zero absolute `/data/...` paths inside `INCODA.md`. Every lane using `<slug>@v<X>` sends byte-for-byte identical bytes from offset `0`.
4. **Zero U+2014 Em Dashes:** Hard-refused everywhere in `INCODA.md`, `manifest.json`, and `bench/*.jsonl`.
5. **Cryptographic Pinning:** `manifest.json` records `byte0_sha256` equal to the exact SHA-256 of `INCODA.md`. Any edit to `INCODA.md` must bump `version` and recompute `byte0_sha256`.
6. **100% OPEN & Cleanroom:** Every pack in `mogos/incodas` carries `visibility: "open_cleanroom"` and `license: "Apache-2.0"`, safe for non-ZDR Emberfab execution.

## 4. Manifest Schema (`mogos.incoda/1`)

```json
{
  "schema": "mogos.incoda/1",
  "id": "incoda_<uuidv7_hex>",
  "slug": "unistruct-starscript",
  "title": "Unistruct & Starscript (.uni / .uni.ts / .ss.ts)",
  "version": "1.2.0",
  "domain": "compilers_languages",
  "oracle_kind": "unic_parity",
  "target_models": ["meta-muse/muse-ember-1.1"],
  "token_budget": 2500,
  "actual_tokens_est": 1480,
  "byte0_sha256": "<64-hex>",
  "visibility": "open_cleanroom",
  "license": "Apache-2.0",
  "status": "verified|candidate|climbing",
  "metrics": {
    "baseline_dev_pass": null,
    "adapted_dev_pass": null,
    "baseline_unseen_pass": null,
    "adapted_unseen_pass": null,
    "lift_pp": null,
    "last_eval_ts": null
  },
  "used_by": ["V2-01 DiffCompFab", "V2-02 UniPort+Rosetta"]
}
```

## 5. Benchmark Task Schema (`bench/dev.jsonl` & `bench/unseen.jsonl`)

Each JSONL line defines one self-contained deterministic challenge:
- `id`: unique task id (`dev-01`, `unseen-01`, ...)
- `prompt`: exact user task prompt (identical across `baseline` and `adapted` runs)
- `oracle_kind`: `unic_parity` | `unic_check` | `om_check` | `python_exec` | `bun_exec` | `html_design_guard` | `json_schema` | `grader_discriminative`
- `oracle_spec`: machine-readable assertion config (e.g., `input_json`, `expected_stdout`, `test_code`, `required_keys`, `forbid_patterns`)

## 6. IncodaFab Promotion Law (Paired A/B Discipline)

An Incoda version `v(t+1)` replaces `v(t)` ONLY when:
1. `validate` exits `0` (`<= 2,500` tokens, zero em dashes, zero dynamic tokens).
2. Paired A/B evaluation on `bench/dev.jsonl` shows strict improvement (or higher compression at equal pass rate).
3. Evaluation on the held-out `bench/unseen.jsonl` (NEVER exposed to the mutator) shows `adapted_unseen_pass >= baseline_unseen_pass` AND satisfies promotion floor (`>= +5pp` lift OR `>= 93%` unseen pass rate).
