# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Architecture Elegance Designer)

Every WRONG block below violates a hard law; every RIGHT block satisfies it. Copy the shape, change only the module constants the prompt fixes.

## Exemplar A: friction must name a hurting change
WRONG (vibe finding, no change named):
```json
{"id": "F1", "change_that_hurts": "the parser feels messy", "touched_paths": ["parser.ts"]}
```
RIGHT (concrete change plus every touched path):
```json
{"id": "F1", "change_that_hurts": "adding a header field touches the parser, the retry loop, and two snapshot tests", "touched_paths": ["parser.ts", "retry.ts", "parser.snapshot", "retry.snapshot"]}
```

## Exemplar B: one move per friction
WRONG (undecided, two moves):
```json
{"friction_id": "F1", "move": "maybe freeze or split", "cheapens": "", "seam": ""}
```
RIGHT (single move with the change it cheapens):
```json
{"friction_id": "F1", "move": "seam", "cheapens": "adding a second renderer becomes a config flag flip", "seam": "renderer <-> renderer-pro"}
```

## Exemplar C: single owner per invariant
WRONG (dual ownership):
```json
{"invariant_owners": {"retry_budget": "client", "idempotency_replay": "client"}}
```
RIGHT (each invariant owned once, the enforcer named):
```json
{"invariant_owners": {"retry_budget": "client", "idempotency_replay": "server"}}
```

## Exemplar D: static seam, honest pro side
WRONG (runtime dispatch inside the caller, invented pro):
```json
{"default_module": "renderer", "pro_module": "renderer-fast", "contract": "render", "selection": "if (mode === pro) inside page component", "status": "ready"}
```
RIGHT (static selection point, missing side declared a gap):
```json
{"default_module": "renderer", "pro_module": "renderer-pro", "contract": "render", "selection": "build flag RENDERER=pro at composition root", "status": "PROOF_GAP"}
```

## Exemplar E: frozen contract completeness
WRONG (no error shape, no owner):
```json
{"boundary": "render", "version": "1", "inputs": "Block[]", "outputs": "HTML string", "ordering": "document order", "owner": ""}
```
RIGHT (errors and owner present):
```json
{"boundary": "render", "version": "1", "inputs": "Block form with typed nodes", "outputs": "HTML string", "errors": "RenderError with node path on unknown node kind", "ordering": "document order preserved", "owner": "renderer"}
```

## Pre-Flight Anchor (check before emitting)
1. Stage 0: every inventory entry has module, surface, callers, owner; Stage 1: every friction names the change that hurts and all touched paths.
2. Stage 2: exactly one move per friction (`freeze`, `seam`, `merge`, `split`), each naming the future change it cheapens.
3. Every frozen contract states boundary, version, inputs, outputs, errors, ordering, and one owner module.
4. `invariant_owners` maps each invariant to exactly one module; no "team" owner, no dual ownership.
5. Seams use the `moduleX <-> moduleX-pro` static pair spelling with a composition-time selection point; unwritten pro sides are `PROOF_GAP` with a deferred trigger.
6. Verdict follows the rules (`FREEZE_FIRST` beats `RESTRUCTURE` beats `READY`); zero em dashes; JSON only when the prompt asks for JSON only.
