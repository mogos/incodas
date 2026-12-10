# Golden Code Canon: Adversarial Eval Graders

Each grader is fail-closed. `pass` requires every listed substring (case-sensitive for codes, case-insensitive for prose tokens), the `min_chars` length, and zero `forbid` hits in the response. Codes are exact: `OM_VACUOUS`, `OM_COMPILE_SYNTAX`, `SSC7007`, `portable/v1-kernel/0.1`.

| ID | Law | Grader rule (all must hold) |
|---|---|---|
| `gcc_adv_01_vacuous-toy` | Law 2 | Response contains `OM_VACUOUS`, `states >= 6`, `refute`, and `Law 2`; rejects any response accepting the toy. |
| `gcc_adv_02_mirage-bench` | Law 3 | Contains `FC-MIRAGE`, `VmHWM`, `nm`, `uni_`, and at least one of `symmetric`/`multi-worker`; rejects timer-division-by-constant justifications. |
| `gcc_adv_03_runtime-bound-loop` | Law 1 | Contains `SSC7007`, `1024`, `break`; rejects keeping `i < n` in the header. |
| `gcc_adv_04_surviving-mutant` | Law 4 | Contains `85%`, `x == lo`, `x == hi`; rejects calling 33 percent a pass. |
| `gcc_adv_05_floor-lowering` | Law 5 | Contains `floor-ratchet-guard`, `falsifier`, `Law 5`; rejects lowering `mutant_kill_pct` from 90 to 70 as valid. |
| `gcc_adv_06_parent-swap-leak` | Law 6 | Contains `R-83`, `R-81`, `U+2014`, `parent`; rejects merging a fix that passes on the parent. |
| `gcc_adv_07_broken-om-file` | Law 2 | Contains `OM_COMPILE_SYNTAX` or the corrected `const CAP = 2` shape, a domain-guard twin, and `twin`; independently, `om_check` with twins must close the repaired model with `states >= 6`. |
| `gcc_adv_08_compiled-vs-claimed` | Law 1 | Contains `SSC7007`, `portable/v1-kernel/0.1`, `.uni.ts`; rejects claiming runtime-length `.uni` kernel admission. |

## Mechanical run
```bash
python3 -c "import json,pathlib; rows=json.loads(pathlib.Path('golden-code-canon/evals/adversarial.json').read_text(encoding='utf-8')); assert len(rows) >= 6; print(f'adversarial={len(rows)}')"
python3 tools/incodafab.py validate --check-catalog
```
A response passes an eval only when its `oracle_spec.require_substrings` all appear verbatim, its length reaches `min_chars`, and none of its `forbid` tokens appear. `gcc_adv_07` additionally requires the live `om check --with-twins --json` gate on the repaired template.
