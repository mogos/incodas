# Layer 3: Tools and Scripts (Exact Commands and Templates)

## Validate a JSON answer artifact end to end
```bash
python3 -m json.tool answer.json > /dev/null && echo JSON_OK
python3 - <<'PY'
import json, subprocess, sys, tempfile, pathlib, difflib
obj = json.loads(open("answer.json").read())
assert set(obj) >= {"reference_py", "buggy_1_py", "grader_py"}, obj.keys()
ref, bug, grd = obj["reference_py"], obj["buggy_1_py"], obj["grader_py"]
assert ref != bug and len(bug.strip()) >= 60
diff = list(difflib.unified_diff(bug.splitlines(), ref.splitlines(), lineterm=""))
changed = [d for d in diff if d[:1] in "+-" and not d.startswith(("---", "+++"))]
print("changed_lines:", len(changed))
assert len(changed) <= 20, "repair arc too broad"
for name, code, want_zero in [("reference", ref, True), ("buggy_1", bug, False)]:
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)
        (p / "solution.py").write_text(code)
        (p / "test_grader.py").write_text(grd)
        r = subprocess.run([sys.executable, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=10)
        print(name, r.returncode, (r.stdout + r.stderr)[-200:])
        assert (r.returncode == 0) == want_zero, name
print("GRADER_DISCRIMINATIVE_OK")
PY
```

## Grader skeleton (adapt the oracle, keep the discipline)
```python
import random, copy
import solution as s

class Oracle:
    pass  # replace with a spec-first brute-force model

def expect_raises(fn, exc=ValueError):
    try:
        fn(); raise AssertionError("expected raise")
    except exc:
        pass

# 1. empty / singleton
# 2. headline examples
# 3. boundary on both sides of every comparison
# 4. tie-breaks in both insertion orders
# 5. error paths with exact exception types
# 6. input non-mutation via copy.deepcopy snapshots
# 7. round-trip / idempotence invariants
# 8. seeded differential fuzz vs brute-force oracle
rng = random.Random(20240229)
for _ in range(300):
    case = []
    assert s.solve(case) == Oracle.solve(case)
print("OK")
```

## Refusal greps on the emitted JSON
```bash
python3 -c "
import json,sys
raw=open('answer.json').read(); obj=json.loads(raw)
assert '\u2014' not in raw
for k in ('reference_py','buggy_1_py','grader_py'):
    assert k in obj and obj[k].strip(), k
    assert 'TODO' not in obj[k] and 'FIXME' not in obj[k]
assert obj['grader_py'].count('assert') >= 10
print('assert_density_ok', obj['grader_py'].count('assert'))"
grep -n "NotImplementedError" answer.json   # must be empty: stubs are refused as bugs
```

## Timing guard
```bash
python3 - <<'PY'
import json, subprocess, sys, tempfile, pathlib, time
obj = json.loads(open("answer.json").read())
t0 = time.time()
with tempfile.TemporaryDirectory() as td:
    p = pathlib.Path(td)
    (p / "solution.py").write_text(obj["reference_py"])
    (p / "test_grader.py").write_text(obj["grader_py"])
    r = subprocess.run([sys.executable, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=10)
assert r.returncode == 0 and time.time() - t0 < 2.0
print("TIMING_OK")
PY
```
