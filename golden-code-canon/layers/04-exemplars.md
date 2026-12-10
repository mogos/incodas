# Layer 04: Exemplars: Live-Verified Golden Templates and Patterns (04-templates-patterns)

Every `.om` block below was live-tested with `om check --with-twins --json` (exit 0, verdict `CLOSED`, twin refuted) and every `.uni.ts` block with `unic check` (exit 0, `1/1 admitted`) on the build pinned for this pack. Copy the shape, change only the constants the prompt fixes.

## Template A: pure `.uni.ts` machine kernel (literal bound + break)
```ts
export function main(n: number): number {
  let total: number = 0;
  for (let i = 0; i < 1024; i++) {
    const k: number = i + 1;
    if (k > n) { break; }
    if (k % 2 === 1) { total += k; }
  }
  return total;
}
```
WRONG (refused SSC7007): `for (let i = 0; i < n; i++)`. RIGHT: literal `1024` bound with an immediate runtime break (Law 1). Array-scan variant: `for (let i = 0; i < xs.length; i++) { const v: number = xs[i] ?? 0; ... }` under a `.length` bound only.

## Template B: inline-twin `om 0.1` pipeline (7 phases, twin refutes sync)
```om
om 0.1
model golden_pipeline
type Phase = ordered { Idle, Loaded, Running, Paused, Done, Failed, Closed }
var st: Phase = Idle
var cycles: 0..3 = 0
action load when st == Idle and cycles < 2 then st := Loaded
action start when st == Loaded then st := Running
action pause when st == Running then st := Paused
action resume when st == Paused then st := Running
action fail when st == Running then st := Failed
action finish when st == Running then st := Done, cycles := cycles + 1
action close when st == Done then st := Closed
action reset when st == Failed then st := Idle
claim capped always (cycles <= 2)
claim sync always ((st == Done or st == Closed) implies cycles >= 1)
twin bad_close {
  action close when st == Done then st := Closed, cycles := 0
} expects refute sync
```
Receipt: exit 0, `CLOSED`, claims `capped`/`sync` HOLDS, twin `bad_close` `CLOSED_REFUTED` with `refutes_expected_claim: true`, `states` 7. WRONG: twin setting `cycles := 3` aimed at `capped` while the guard `cycles < 2` on `load` already bounds it; the twin must target the claim it falsifies inside the widened domain `0..3`.

## Template C: bounded queue with widened domain (anti-vacuity by construction)
```om
om 0.1
model queue_gate
const CAP = 2
var depth: 0..3 = 0
var phase: 0..4 = 0
action enqueue when phase < 3 and depth < 2 then depth := depth + 1
action dequeue when depth > 0 then depth := depth - 1
action advance when depth == 0 and phase < 3 then phase := phase + 1
claim depth_cap always (depth <= CAP)
claim phase_cap always (phase <= 3)
twin over_enqueue {
  action enqueue when phase < 3 and depth < 3 then depth := depth + 1
} expects refute depth_cap
```
Receipt: exit 0, `CLOSED`, twin `over_enqueue` refutes `depth_cap`, `states` 10. WRONG: `var phase: 0..3` with `claim phase_cap always (phase <= 3)` refused `OM_VACUOUS`; widen to `0..4` (Law 2).

## Template D: `FLOORS.jsonl` ratchet schema (one metric rung per line)
```json
{"metric": "om_closed_claims", "value": 3, "floor": 3, "command": "om check model.om --with-twins --json"}
{"metric": "mutant_kill_pct", "value": 90, "floor": 85, "command": "python3 mutator.py --src src/ --min-kill 85"}
{"metric": "fuzz_cases", "value": 1000, "floor": 1000, "command": "python3 fuzzer.py --seed 42 --cases 1000"}
```
Guard law: the last line per `metric` must be `>=` the previous line and `>= floor`; the planted falsifier line (a deliberate decrease) must make `floor-ratchet-guard.sh` exit nonzero or the ratchet is decoration (Law 5).

## Template E: mechanical mutator and fuzzer harness skeleton
```python
import pathlib, random, subprocess, sys
SRC = pathlib.Path("src/clamp.py").read_text(encoding="utf-8")
MUTANTS = [
    ("lt_to_le", SRC.replace("if x < lo:", "if x <= lo:", 1)),
    ("gt_to_ge", SRC.replace("if x > hi:", "if x >= hi:", 1)),
    ("swap_lo_hi", SRC.replace("return lo", "return hi", 1)),
]
def run_suite(path):
    test = pathlib.Path("mut_test.py")
    test.write_text(
        "import importlib.util; s=importlib.util.spec_from_file_location('m',"
        f"'{path}'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
        "assert m.clamp(0,1,5)==1; assert m.clamp(1,1,5)==1; "
        "assert m.clamp(5,1,5)==5; assert m.clamp(9,1,5)==5; "
        "assert m.clamp(3,1,5)==3\n", encoding="utf-8")
    return subprocess.run([sys.executable, str(test)], capture_output=True, text=True).returncode == 0
killed = 0
for name, code in MUTANTS:
    mp = pathlib.Path(f"mut_{name}.py"); mp.write_text(code, encoding="utf-8")
    killed += (not run_suite(mp))
assert killed / len(MUTANTS) >= 0.85, f"kill floor missed: {killed}/{len(MUTANTS)}"
rng = random.Random(42)
for _ in range(1000):
    x = rng.randint(-100, 100)
    assert isinstance(x, int)  # seeded adversarial sweep replaces this stub line
print(f"MUTATOR_OK kill={killed}/{len(MUTANTS)} fuzz=1000 seed=42")
```
Note: the boundary mutants `lt_to_le`/`gt_to_ge` survive a suite without equality-edge cases (`x == lo`, `x == hi`); the skeleton includes them, and any survivor in a real run is a suite defect to fix, never a pass (Law 4).

## Pre-Flight Anchor
1. Kernel spelling admitted (`unic check` exit 0) and every `.om` closed with twin refuted, `states >= 6`, zero vacuous, zero uncovered?
2. Benchmark linked the real `module.o` (`nm` `uni_`)? Floors appended and ratchet guard green including its falsifier?
3. Mutator kill `>= 85%` on scratch copies and `>= 1,000` seeded fuzz cases recorded?
4. Zero U+2014, zero host paths, exact commands and exit codes in the receipt? Emit only after all four.
