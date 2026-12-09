# Layer 04: Contrastive Exemplars & Pre-Flight Anchor

## Passing JSON Task Array Exemplar
```json
[
  {
    "prompt": "A Rust service writes WAL frames with crc32c checksums but silently skips truncated tail frames on crash recovery. Write a minimal fail-closed recovery parser that validates magic bytes, length bounds, and crc32c, returning an explicit TruncatedTail error with byte offset.",
    "subtopic": "crash-recovery-invariants",
    "must_include_any": ["crc32", "TruncatedTail", "offset", "magic"],
    "must_include_all": ["Result<", "Err("],
    "forbid": ["unwrap()", "TODO: implement"],
    "min_chars": 320
  }
]
```

## Rejected Counter-Exemplar
```json
[
  {
    "prompt": "Explain why good code matters.",
    "subtopic": "general",
    "must_include_any": ["code"],
    "must_include_all": [],
    "forbid": [],
    "min_chars": 50
  }
]
```
Why rejected: vague non-discriminative prompt, trivial `must_include_any` token (`code`), cannot distinguish an expert from a naive baseline.

## Pre-Flight Anchor
Verify before output: valid JSON array? >=40-char concrete engineering prompts? zero U+2014 em dashes? zero host paths? discriminative `must_include_any`/`must_include_all`/`forbid` tokens? Emit ONLY the clean artifact.
