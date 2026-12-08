# Layer 3: Tools and Scripts (Exact Commands and Harnesses)

## Compile and smoke-check a solution module
```bash
python3 -m py_compile solution.py
python3 -c "import solution; print([n for n in dir(solution) if not n.startswith('_')])"
```

## Generic seeded property harness template (adapt names, keep structure)
```python
import random, solution as s

def gen_value(rng, depth=0):
    choices = ["none", "bool", "int", "str"] + (["list"] if depth < 4 else [])
    kind = rng.choice(choices)
    if kind == "none": return None
    if kind == "bool": return rng.choice([True, False])
    if kind == "int": return rng.choice([0, 1, -1, 127, 128, -129, 2**63 - 1, -(2**63), rng.randint(-10**6, 10**6)])
    if kind == "str": return "".join(rng.choice("abz09 \u00e9\u4e2d") for _ in range(rng.randint(0, 8)))
    return [gen_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]

rng = random.Random(1234)
for i in range(500):
    x = gen_value(rng)
    raw = s.encode_tree(x)
    assert s.decode_tree(raw) == x, x
    assert s.encode_tree(s.decode_tree(raw)) == raw
    for cut in range(len(raw)):
        try:
            s.decode_tree(raw[:cut]); raise AssertionError(f"truncated accepted at {cut}")
        except s.DecodeError:
            pass
print("OK")
```

## Malformed-input sweep (only the documented error may escape)
```python
import random, solution as s
rng = random.Random(7)
base = s.encode_tree({"k": [1, "x", None]}) if hasattr(s, "encode_tree") else b"\x05\x01\x03"
cases = [b"", b"\x80", b"\xff" * 12, base + b"\x00"]
for _ in range(300):
    buf = bytearray(base)
    for _ in range(rng.randint(1, 3)):
        if buf: buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
    cases.append(bytes(buf))
for c in cases:
    try:
        s.decode_tree(c)
    except s.DecodeError:
        pass
    except Exception as e:
        raise AssertionError(f"leaked {type(e).__name__} on {c!r}")
print("OK")
```

## Refusal greps on your own output before submitting
```bash
grep -n "eval(\|exec(\|pickle\|__import__\|random\.\(random\|choice\|randint\)" solution.py   # must be empty in solution code
grep -n "except:" solution.py                                                                # bare except refused
python3 -c "
import ast,sys
tree=ast.parse(open('solution.py').read())
fns=[n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)]
print(fns); sys.exit(0 if 'encode_tree' in fns or fns else 1)"
```

## Canonical JSON self-check values (pinned spelling)
- `1.0` -> `1`, `-0.0` -> `0`, `1e15` integral form when accepted as float -> `1000000000000000`, `1e21` -> `1e+21`, `1e-7` -> `1e-7`, `2.5` -> `2.5`.
- Key order probe: keys `"\ufffd"` and `"\U0001F600"` sort with the astral key first under UTF-16BE ordering.
- String probe: newline -> `\n` two characters, byte `0x01` -> `\u0001`, e-acute emitted raw, never `\u00e9`.
