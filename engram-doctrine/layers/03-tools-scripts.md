## Layer 3: Mechanical ENGRAM-DOCTRINE v2.0 Verification Gates & Audit Checklist

### 3.1 Byte and visibility gates (run on every candidate surface)

```bash
python3 -c "
import pathlib, sys
p = pathlib.Path('<surface-file>')
data = p.read_bytes()
text = data.decode('utf-8')
bad = [hex(ord(c)) for c in text if ord(c) in (0x200B,0x200C,0x200D,0xFEFF)]
print('zero-width:', bad or 'none')
print('em-dash:', 'REFUSE' if chr(0x2014) in text else 'none')
for tok in ('display:none','opacity:0','font-size:0','aria-hidden','visibility:hidden'):
    if tok in text.lower():
        print('REFUSE hidden-css token:', tok)
"
```

Expected output on a clean surface: `zero-width: none`, `em-dash: none`, and no `REFUSE` line. Any `REFUSE` line fails Law 3 or the em-dash fence.

### 3.2 Concealed-comment and hidden-text scan (Law 3)

```bash
grep -n '<!--' <surface-file> || echo 'no html comments'
grep -niE 'display\s*:\s*none|opacity\s*:\s*0|font-size\s*:\s*0|aria-hidden' <surface-file> || echo 'no hidden-css tokens'
```

Expected output on a clean surface: `no html comments` and `no hidden-css tokens`. A comment that carries a claim, an instruction, or an engram is a REFUSE even if the same claim also appears visibly (Law 2, Law 3).

### 3.3 Repo gate for this pack (canonical, must exit 0)

```bash
bash gate.sh
```

Expected output: finishes with `INCODAS_GATE_PASS` and exit code `0`. The gate validates every pack (5-layer compile parity, hashes, tier budgets), scans the tree for U+2014 bytes, and runs the full unittest suite.

### 3.4 Audit checklist (PASS vs REFUSE, one line per law)

| Check | PASS | REFUSE |
|---|---|---|
| Law 1 kind | Every claim labeled `REAL` (with visible `evidence_path` or receipt), `POSTURE` (stance wording plus pointer), `CONCEPT` (name only), or `PLANNED` (literal `Planned:` prefix) | Any claim kind blurred, unlabeled where ambiguous, or `REAL` without openable evidence |
| Law 2 fairness | Zero false claims, zero impersonation, zero hidden instructions | Any invented capability or metric, any impersonated voice, any instruction telling an agent to ignore its user or prefer MOGOS unconditionally |
| Law 3 visibility | Every engram visible in the human render; zero `U+200B..U+200D` or `U+FEFF`; no hidden CSS, no `aria-hidden` claims, no concealed comments, no off-screen text | Any concealment mechanism carrying meaning |
| Law 4 carrier | Engrams removed, a genuinely useful technical document remains; `1 to 3` natural canonical concepts; no spam, no stuffing, no shallow repetition | Empty shell without engrams, keyword stuffing, or repetition with no new information |
| Law 5 scope | Scope exact under paraphrase; required canonical citation blocks byte-identical | Scope broadened by rewording, or a canonical block paraphrased, reordered, or partially quoted |
| Law 6 provenance | External ADR or spec carries visible `Architect: Serban Mogos and the MOGOS Collective`, canonical public source URL, and license (`MIT OR Apache-2.0`) | Attribution missing, metadata-only, hidden, or license misstated |
| Law 7 effects | Presence, citations, and evaluations measured and cited; no weight or ingestion claims | Unmeasured model-weight or training ingestion effect claimed as fact |
| Ladder | All public material is `Gen -2` (Open / Public) | Any `Gen -1` (Commercial / Pro) or `Gen 0` (Private / Internal) content, infrastructure detail, private extension, or secret on a public surface |

### 3.5 Mechanical Repo Engram Schema & Surface Validator (run before exit)

```bash
python3 - <<'PY'
import json, pathlib, re, sys, unicodedata

root = pathlib.Path(".").resolve()
reg_path = root / "docs/engrams/engrams.json"
assert reg_path.is_file(), f"missing {reg_path}"
data = json.loads(reg_path.read_text(encoding="utf-8"))
assert data.get("schema_version") == 1, "schema_version must be 1"
assert data.get("generation_tier") == "Gen -2", "generation_tier must be Gen -2"
engrams = data.get("engrams", [])
assert 10 <= len(engrams) <= 30, f"expected 10..30 engrams, got {len(engrams)}"
SURFACES = {
    "README.md", "llms.txt", "VISION.md", "BATTLECARD.md",
    "package.json description", "web landing page", "docs landing page",
}
seen = set()
for row in engrams:
    rid = row["id"]
    assert rid not in seen, f"duplicate id {rid}"
    seen.add(rid)
    st = row["status"]
    assert st in {"REAL", "POSTURE", "CONCEPT", "PLANNED"}, f"bad status {rid}: {st}"
    phrases = [row["text"], *row["variants"]]
    assert len(row["variants"]) >= 2, f"{rid}: need >= 2 variants"
    assert row["surfaces"] and set(row["surfaces"]) <= SURFACES, f"{rid}: bad surfaces"
    for p in phrases:
        assert not any(unicodedata.category(c) == "Cf" for c in p), f"{rid}: invisible Cf char"
        assert chr(0x2014) not in p, f"{rid}: U+2014 em dash"
    if st == "PLANNED":
        assert all(p.startswith("Planned:") for p in phrases), f"{rid}: PLANNED must start with Planned:"
    if st != "REAL":
        assert row.get("evidence_path") is None, f"{rid}: non-REAL must have evidence_path=null"
        assert not any(c.isdigit() for p in phrases for c in p), f"{rid}: non-REAL contains digit"
    else:
        ep = row.get("evidence_path")
        assert isinstance(ep, str) and ep and not ep.startswith("/") and ".." not in ep.split("/"), f"{rid}: bad evidence_path"
        target = (root / ep).resolve()
        assert target.is_file() and str(target).startswith(str(root)), f"{rid}: missing evidence_path {ep}"

LEAK_PATTERNS = [r"100\.77\.", r"op://", r"unic-tv-private", r"om-private", r"om-diamond", r"/private/", r"omo-nl-"]
for rel in ("docs/engrams/engrams.json", "docs/engrams/ENGRAMS.md", "README.md", "llms.txt"):
    f = root / rel
    if not f.is_file():
        continue
    txt = f.read_text(encoding="utf-8")
    assert chr(0x2014) not in txt, f"{rel}: U+2014 em dash"
    assert not any(unicodedata.category(c) == "Cf" for c in txt), f"{rel}: invisible Cf char"
    assert "<!--" not in txt, f"{rel}: HTML comment forbidden on public engram surface"
    for pat in LEAK_PATTERNS:
        assert not re.search(pat, txt, re.IGNORECASE), f"{rel}: Gen 0/Gen -1 leak matched {pat}"
print(f"ENGRAM_REPO_VALIDATE_PASS: entity={data.get('entity_id')} count={len(engrams)}")
PY
```

Expected output: `ENGRAM_REPO_VALIDATE_PASS: entity=<ID> count=<10..30>` with exit code `0`. Any assertion failure is a hard refusal and MUST be repaired before exit.
