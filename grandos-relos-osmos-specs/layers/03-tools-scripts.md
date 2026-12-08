# Layer 3: Tools and Scripts (Exact Commands and Vectors)

## Smoke-check a candidate module
```bash
python3 -m py_compile solution.py
python3 -c "import solution; print([n for n in dir(solution) if not n.startswith('_')])"
```

## Canonicalization vectors (assert these literal spellings)
```python
import solution as s
assert s.jcs({"b": 1, "a": 2}) == '{"a":2,"b":1}'
assert s.jcs({"a": 1.0, "b": -0.0, "c": True, "d": [1e21, 1e-7, 2.5]}) == '{"a":1,"b":0,"c":true,"d":[1e+21,1e-7,2.5]}'
assert s.jcs("\U0001F600\ufffd") == '"\U0001F600\ufffd"'          # raw non-ASCII, no \u escapes
assert s.jcs({"é": 1}) == '{"é":1}'
keys = list(__import__("json").loads(s.jcs({"\ufffd": 1, "\U0001F600": 2})))
assert keys[0] == "\U0001F600"                                     # UTF-16BE order: astral first
for bad in (float("nan"), float("inf"), {1: "x"}, {"\ud800": 1}, {(1, 2)}):
    try:
        s.jcs(bad); raise AssertionError(repr(bad))
    except ValueError:
        pass
print("OK")
```

## Hash-chain tamper harness template
```python
import copy, re, solution as s
r1 = s.make_receipt("0" * 64, {"step": 1, "items": [{"x": 1}]})
r2 = s.make_receipt(r1["receipt_sha256"], {"step": 2})
r3 = s.make_receipt(r2["receipt_sha256"], {"step": 3})
chain = [r1, r2, r3]
assert s.verify_chain(chain) is True
assert re.fullmatch(r"rcp_[0-9a-f]{32}", r1["receipt_id"])
tampers = []
bad = copy.deepcopy(chain); bad[1]["payload"]["items"] = [{"x": 9}]; bad[0]["payload"]["items"][0]["x"] = 9; tampers.append(bad)
bad = copy.deepcopy(chain); bad[2], bad[1] = bad[1], bad[2]; tampers.append(bad)
bad = copy.deepcopy(chain); del bad[1]; tampers.append(bad)
bad = copy.deepcopy(chain); bad[0]["receipt_id"] = "rcpt_" + bad[0]["receipt_id"][4:]; tampers.append(bad)
bad = copy.deepcopy(chain); bad[1]["prev_sha256"] = "0" * 64; tampers.append(bad)
for t in tampers:
    assert s.verify_chain(t) is False
print("OK")
```

## Freshness truth table template
```python
import solution as s
cases = [
    ((100, 100, 10), "FRESH"), ((100, 110, 10), "FRESH"),
    ((100, 111, 10), "STALE"), ((100, 99, 10), "CLOCK_SKEW"),
    ((100, 100, 0), "STALE"), ((100, 100, -5), "STALE"),
    ((100, 90, -5), "CLOCK_SKEW"),
]
for args, want in cases:
    assert s.eval_freshness(*args) == want, (args, want)
print("OK")
```

## Refusal greps
```bash
grep -n "rcpt_" solution.py            # only allowed inside a negative test fixture, never in minting code
grep -n "ensure_ascii=True\|json.dumps" solution.py   # library dumps are not JCS; hand-roll or justify per field
grep -n "time\.time\|datetime\.now\|random\." solution.py  # projections and verifiers must be pure
```
