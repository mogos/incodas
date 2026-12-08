#!/usr/bin/env python3
"""IncodaFab: Mechanical Validator, CachePack Compiler, Paired A/B Evaluator, Hill-Climber & Synthesizer for MOGOS InCoDas (v1/v2).

Usage:
  incodafab.py validate [--root <dir>] [--fix-hashes] [--min-packs 10]
  incodafab.py pack     --slug <slug> [--root <dir>]
  incodafab.py eval     --slug <slug> [--split dev|unseen] [--root <dir>] [--limit N]
  incodafab.py climb    --slug <slug> [--rounds 2] [--root <dir>]
  incodafab.py synth    --slug <slug> --domain "<desc>" --oracle <kind> [--root <dir>]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
import pathlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

GATEWAY_BASE = os.environ.get("EMBERFAB_GATEWAY_BASE", "http://127.0.0.1:18420")
MODEL_ID = "meta-muse/muse-ember-1.1"
UNIC_BIN = os.environ.get("EMBERFAB_UNIC_BIN", "/home/fleet/.local/bin/unic")
OM_BIN = os.environ.get("EMBERFAB_OM_BIN", "/home/fleet/.local/bin/om")
BUN_BIN = os.environ.get("EMBERFAB_BUN_BIN", "/home/fleet/.local/bin/bun")
PYTHON_BIN = os.environ.get("EMBERFAB_PYTHON_BIN", "/home/fleet/.local/bin/python3")
DESIGN_GUARD_SH = os.environ.get(
    "EMBERFAB_DESIGN_GUARD",
    "/data/.worktrees/universe-wo-mogos-01721-r3-main-full/11-COLLECTIVE/collective-shell/immune/fences/star-unified-design-guard.sh",
)

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs"}
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
TOKEN_CEILING = 15000
MAX_BYTES = TOKEN_CEILING * 4
FORBIDDEN_DYNAMIC_RE = re.compile(
    r"\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|/data/\.worktrees/|/data/tmp/",
    re.I,
)


def uuidv7_hex() -> str:
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    u = (ms << 80) | (0x7 << 76) | (secrets.randbits(12) << 64) | (0x2 << 62) | secrets.randbits(62)
    return f"{u:032x}"


def utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def est_tokens(text: str) -> int:
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def discover_packs(root: pathlib.Path) -> list[pathlib.Path]:
    packs: list[pathlib.Path] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def validate_pack(pack_dir: pathlib.Path, fix_hashes: bool = False) -> tuple[list[str], dict]:
    errs: list[str] = []
    slug = pack_dir.name
    incoda_p = pack_dir / "INCODA.md"
    man_p = pack_dir / "manifest.json"
    dev_p = pack_dir / "bench/dev.jsonl"
    unseen_p = pack_dir / "bench/unseen.jsonl"

    if not incoda_p.exists():
        errs.append(f"{slug}: missing INCODA.md")
        return errs, {}
    if not man_p.exists():
        errs.append(f"{slug}: missing manifest.json")
        return errs, {}

    raw_bytes = incoda_p.read_bytes()
    text = raw_bytes.decode("utf-8", errors="strict")
    lines = text.splitlines()
    tok_est = est_tokens(text)
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()

    if "\u2014" in text:
        errs.append(f"{slug}: U+2014 em dash inside INCODA.md")
    if not lines or not lines[0].startswith("[INCODA-PREFIX:"):
        errs.append(f"{slug}: INCODA.md line 1 must start with [INCODA-PREFIX:")
    if not lines or lines[-1].strip() != "[INCODA-END]":
        errs.append(f"{slug}: INCODA.md final line must be [INCODA-END]")
    if tok_est > TOKEN_CEILING:
        errs.append(f"{slug}: INCODA.md exceeds global v2 token ceiling ({tok_est} > {TOKEN_CEILING})")
    m_dyn = FORBIDDEN_DYNAMIC_RE.search(text)
    if m_dyn:
        errs.append(f"{slug}: dynamic cache-busting token in INCODA.md ({m_dyn.group(0)})")

    try:
        man = json.loads(man_p.read_text(encoding="utf-8"))
    except Exception as e:
        errs.append(f"{slug}: invalid manifest.json ({e})")
        return errs, {}

    if man.get("schema") not in ("mogos.incoda/1", "mogos.incoda/2"):
        errs.append(f"{slug}: manifest schema must be mogos.incoda/1 or mogos.incoda/2")
    tier = str(man.get("tier") or ("micro" if man.get("schema") == "mogos.incoda/1" else "full"))
    tier_cap = TIER_CEILINGS.get(tier, TOKEN_CEILING)
    declared_budget = min(int(man.get("token_budget") or tier_cap), TOKEN_CEILING)
    if tok_est > declared_budget:
        errs.append(f"{slug}: INCODA.md exceeds {tier} budget ({tok_est} > {declared_budget})")
    if man.get("slug") != slug:
        errs.append(f"{slug}: manifest slug '{man.get('slug')}' != dir '{slug}'")
    if man.get("visibility") != "open_cleanroom":
        errs.append(f"{slug}: visibility must be open_cleanroom")
    if man.get("license") not in ("Apache-2.0", "MIT"):
        errs.append(f"{slug}: license must be Apache-2.0 or MIT")

    if fix_hashes:
        changed = False
        if man.get("byte0_sha256") != actual_sha:
            man["byte0_sha256"] = actual_sha
            changed = True
        if man.get("actual_tokens_est") != tok_est:
            man["actual_tokens_est"] = tok_est
            changed = True
        if changed:
            man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    else:
        if man.get("byte0_sha256") != actual_sha:
            errs.append(f"{slug}: byte0_sha256 mismatch (manifest={man.get('byte0_sha256')}, actual={actual_sha})")

    dev_n = 0
    unseen_n = 0
    for lbl, bp in (("dev", dev_p), ("unseen", unseen_p)):
        if not bp.exists():
            errs.append(f"{slug}: missing bench/{lbl}.jsonl")
            continue
        seen_ids: set[str] = set()
        for idx, ln in enumerate(bp.read_text(encoding="utf-8").splitlines(), 1):
            if not ln.strip():
                continue
            if "\u2014" in ln:
                errs.append(f"{slug}: U+2014 em dash in bench/{lbl}.jsonl:{idx}")
            try:
                t = json.loads(ln)
            except Exception as e:
                errs.append(f"{slug}: bad JSON in bench/{lbl}.jsonl:{idx}: {e}")
                continue
            tid = str(t.get("id") or "")
            if not tid or tid in seen_ids:
                errs.append(f"{slug}: missing/dup id in bench/{lbl}.jsonl:{idx}")
            seen_ids.add(tid)
            if not t.get("prompt") or not t.get("oracle_kind"):
                errs.append(f"{slug}: missing prompt/oracle_kind in bench/{lbl}.jsonl:{idx}")
        if lbl == "dev":
            dev_n = len(seen_ids)
        else:
            unseen_n = len(seen_ids)
        if len(seen_ids) < 2:
            errs.append(f"{slug}: bench/{lbl}.jsonl needs >=2 tasks (found {len(seen_ids)})")

    summary = {
        "slug": slug,
        "title": man.get("title", slug),
        "version": man.get("version", "1.0.0"),
        "domain": man.get("domain", ""),
        "oracle_kind": man.get("oracle_kind", ""),
        "tokens_est": tok_est,
        "byte0_sha256": actual_sha,
        "dev_tasks": dev_n,
        "unseen_tasks": unseen_n,
        "status": man.get("status", "candidate"),
        "metrics": man.get("metrics") or {},
        "used_by": man.get("used_by") or [],
    }
    return errs, summary


def cmd_validate(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    packs = discover_packs(root)
    all_errs: list[str] = []
    catalog_entries: list[dict] = []

    if len(packs) < args.min_packs:
        all_errs.append(f"Found only {len(packs)} Incoda packs (< min {args.min_packs})")

    for p in packs:
        errs, summ = validate_pack(p, fix_hashes=args.fix_hashes)
        all_errs.extend(errs)
        if summ:
            catalog_entries.append(summ)

    catalog = {
        "schema": "mogos.incoda-catalog/1",
        "pack_count": len(catalog_entries),
        "packs": catalog_entries,
    }
    if args.fix_hashes or not (root / "CATALOG.json").exists():
        (root / "CATALOG.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    if all_errs:
        for e in all_errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(f"VALIDATED {len(catalog_entries)} Incoda packs cleanly (0 errors, all <= {TOKEN_CEILING} tok)")
    return 0


def extract_code_block(text: str, preferred_langs: tuple[str, ...] = ()) -> str:
    blocks = re.findall(r"```([a-zA-Z0-9_.\-]*)\n(.*?)```", text, re.S)
    if blocks:
        for lang, code in blocks:
            if lang.lower() in preferred_langs:
                return code.strip()
        return blocks[0][1].strip()
    return text.strip()


def run_oracle(task: dict, response_text: str) -> tuple[bool, str]:
    kind = str(task.get("oracle_kind") or "")
    spec = task.get("oracle_spec") or {}

    if kind in ("unic_parity", "unic_check"):
        code = extract_code_block(response_text, ("ts", "typescript", "uni.ts", "ss.ts", "starscript"))
        with tempfile.TemporaryDirectory(prefix="incoda_uni_", dir="/data/tmp") as td:
            fp = pathlib.Path(td) / "prog.uni.ts"
            fp.write_text(code + "\n", encoding="utf-8")
            if kind == "unic_check":
                proc = subprocess.run([UNIC_BIN, "check", str(fp)], capture_output=True, text=True, timeout=25)
                ok = proc.returncode == 0
                return ok, (proc.stdout + proc.stderr)[-400:]
            in_fp = pathlib.Path(td) / "in.json"
            in_fp.write_text(json.dumps(spec.get("input_json", 7)) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [UNIC_BIN, "test", "--all-targets", "--targets", "ts,c", "--input-file", str(in_fp), "--require-exit-zero", str(fp)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            comb = proc.stdout + proc.stderr
            ok = proc.returncode == 0 and "all-targets identical 1/1" in comb
            if ok and "expected_stdout" in spec:
                # Verify exact stdout via unic run
                r2 = subprocess.run([UNIC_BIN, "run", "--input", str(in_fp), str(fp)], capture_output=True, text=True, timeout=15)
                if str(spec["expected_stdout"]).strip() not in r2.stdout.strip():
                    return False, f"stdout mismatch: got {r2.stdout.strip()!r}, want {spec['expected_stdout']!r}"
            return ok, comb[-400:]

    if kind == "om_check":
        code = extract_code_block(response_text, ("om", ""))
        with tempfile.TemporaryDirectory(prefix="incoda_om_", dir="/data/tmp") as td:
            fp = pathlib.Path(td) / "model.om"
            fp.write_text(code + "\n", encoding="utf-8")
            cmd = [OM_BIN, "check", str(fp), "--json"]
            if spec.get("with_twins"):
                cmd.insert(3, "--with-twins")
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            comb = proc.stdout + proc.stderr
            ok = proc.returncode == 0 and ('"CLOSED"' in comb or '"verdict":"CLOSED"' in comb or '"verdict": "CLOSED"' in comb)
            return ok, comb[-400:]

    if kind == "python_exec":
        code = extract_code_block(response_text, ("python", "py"))
        test_code = str(spec.get("test_code") or "")
        with tempfile.TemporaryDirectory(prefix="incoda_py_", dir="/data/tmp") as td:
            p = pathlib.Path(td)
            (p / "solution.py").write_text(code + "\n", encoding="utf-8")
            (p / "test_eval.py").write_text(test_code + "\n", encoding="utf-8")
            proc = subprocess.run([PYTHON_BIN, "test_eval.py"], cwd=td, capture_output=True, text=True, timeout=10)
            return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]

    if kind == "bun_exec":
        code = extract_code_block(response_text, ("ts", "typescript", "js"))
        test_code = str(spec.get("test_code") or "")
        with tempfile.TemporaryDirectory(prefix="incoda_bun_", dir="/data/tmp") as td:
            p = pathlib.Path(td)
            (p / "solution.ts").write_text(code + "\n", encoding="utf-8")
            (p / "test_eval.ts").write_text(test_code + "\n", encoding="utf-8")
            proc = subprocess.run([BUN_BIN, "run", "test_eval.ts"], cwd=td, capture_output=True, text=True, timeout=10)
            return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]

    if kind == "html_design_guard":
        html = extract_code_block(response_text, ("html", ""))
        if "\u2014" in html:
            return False, "em_dash_present"
        low = html.lower()
        for bad in spec.get("forbid_substrings") or ["monospace", "ui-monospace", "dm mono", "#000000", "<select", "mogosflame"]:
            if bad.lower() in low:
                return False, f"forbidden_token:{bad}"
        if re.search(r"font-family\s*:[^;{}]*\b(inter|space grotesk|roboto|arial)\b", low):
            return False, "forbidden_font_family"
        for req in spec.get("require_substrings") or ["data-theme", "instrument sans", "999px"]:
            if req.lower() not in low:
                return False, f"missing_token:{req}"
        if pathlib.Path(DESIGN_GUARD_SH).exists():
            with tempfile.TemporaryDirectory(prefix="incoda_html_", dir="/data/tmp") as td:
                fp = pathlib.Path(td) / "surface.html"
                fp.write_text(html, encoding="utf-8")
                proc = subprocess.run(["bash", DESIGN_GUARD_SH, "--file", str(fp)], capture_output=True, text=True, timeout=15)
                if proc.returncode != 0:
                    return False, (proc.stdout + proc.stderr)[-400:]
        return True, "DESIGN_GUARD_PASS"

    if kind == "repo_tree_hygiene":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        paths = obj.get("paths") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
        if not isinstance(paths, list) or len(paths) < int(spec.get("min_paths", 4)):
            return False, "missing_paths_list"
        str_paths = [str(x).strip().lstrip("./") for x in paths]
        allowed_root_docs = {"README.md", "AGENTS.md", "LICENSE", "CHANGELOG.md", "ARCHITECTURE.md"}
        for p in str_paths:
            parts = [seg for seg in p.split("/") if seg]
            if not parts:
                continue
            # No stray top-level markdown docs outside canonical root docs
            if len(parts) == 1 and parts[0].endswith(".md") and parts[0] not in allowed_root_docs:
                return False, f"stray_root_doc:{p}"
            # Enforce hierarchical nesting over hyphen-soup on directory segments
            for dseg in parts[:-1]:
                if "-" in dseg and dseg not in ("00-CORE", "01-SPECS", "05-WEB"):
                    return False, f"hyphenated_dir_segment:{dseg}_in_{p}"
        for must_have in spec.get("require_prefixes") or []:
            if not any(p.startswith(must_have) for p in str_paths):
                return False, f"missing_prefix:{must_have}"
        for forbid in spec.get("forbid_paths") or []:
            if any(forbid in p for p in str_paths):
                return False, f"forbidden_path:{forbid}"
        return True, "REPO_TREE_HYGIENE_PASS"

    if kind == "json_schema":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        if spec.get("expect_list"):
            if not isinstance(obj, list) or len(obj) < int(spec.get("min_items", 1)):
                return False, "expected_nonempty_list"
            req_keys = set(spec.get("required_keys") or [])
            for it in obj:
                if not isinstance(it, dict) or not req_keys.issubset(it.keys()):
                    return False, f"missing_keys:{req_keys}"
        else:
            if not isinstance(obj, dict):
                return False, "expected_json_object"
            req_keys = set(spec.get("required_keys") or [])
            if not req_keys.issubset(obj.keys()):
                return False, f"missing_keys:{req_keys - set(obj.keys())}"
        if spec.get("forbid_substrings"):
            for bad in spec["forbid_substrings"]:
                if bad in raw:
                    return False, f"forbidden:{bad}"
        return True, "JSON_SCHEMA_PASS"

    if kind == "grader_discriminative":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        ref_py = str(obj.get("reference_py") or "")
        b1_py = str(obj.get("buggy_1_py") or "")
        grd_py = str(obj.get("grader_py") or "")
        if not (ref_py and b1_py and grd_py) or ref_py == b1_py:
            return False, "incomplete_or_identical_variants"
        with tempfile.TemporaryDirectory(prefix="incoda_grd_", dir="/data/tmp") as td:
            p = pathlib.Path(td)
            (p / "test_grader.py").write_text(grd_py + "\n", encoding="utf-8")
            (p / "solution.py").write_text(ref_py + "\n", encoding="utf-8")
            r_ref = subprocess.run([PYTHON_BIN, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=8)
            if r_ref.returncode != 0:
                return False, f"ref_failed:{(r_ref.stdout + r_ref.stderr)[-250:]}"
            (p / "solution.py").write_text(b1_py + "\n", encoding="utf-8")
            r_b1 = subprocess.run([PYTHON_BIN, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=8)
            if r_b1.returncode == 0:
                return False, "grader_missed_buggy_1"
        return True, "GRADER_DISCRIMINATIVE_PASS"

    return False, f"unsupported_oracle:{kind}"


def call_ember_eval(system_prompt: str | None, user_prompt: str, slug: str, tag: str, cache_key: str) -> tuple[str, dict]:
    msgs = []
    if system_prompt:
        msgs.append({"role": "system", "content": system_prompt})
    msgs.append({"role": "user", "content": user_prompt})
    payload = {
        "model": MODEL_ID,
        "messages": msgs,
        "reasoning_effort": "max",
        "temperature": 0.2,
        "prompt_cache_key": cache_key,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    req = urllib.request.Request(
        f"{GATEWAY_BASE}/c/ef-incodafab/{slug}-{tag}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer local-ch-egress",
            "X-Emberfab-Tier": "B",
        },
        method="POST",
    )
    parts: list[str] = []
    usage: dict = {}
    with urllib.request.urlopen(req) as resp:
        for raw_ln in resp:
            if not raw_ln.startswith(b"data:"):
                continue
            ds = raw_ln[5:].strip()
            if not ds or ds == b"[DONE]":
                continue
            try:
                ev = json.loads(ds)
                if isinstance(ev.get("usage"), dict) and ev["usage"]:
                    usage = ev["usage"]
                choices = ev.get("choices")
                if isinstance(choices, list) and choices:
                    c = (choices[0].get("delta") or {}).get("content")
                    if isinstance(c, str) and c:
                        parts.append(c)
            except Exception:
                pass
    return "".join(parts), usage


def eval_pack_split(pack_dir: pathlib.Path, split: str, incoda_text: str | None, limit: int = 0) -> dict:
    slug = pack_dir.name
    bp = pack_dir / f"bench/{split}.jsonl"
    tasks = [json.loads(ln) for ln in bp.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if limit > 0:
        tasks = tasks[:limit]

    mode = "adapted" if incoda_text is not None else "baseline"
    ckey = f"incoda-{slug}-{mode}"

    def _one(task: dict) -> dict:
        try:
            resp_txt, usage = call_ember_eval(incoda_text, task["prompt"], slug, f"{mode}-{task['id']}", ckey)
            ok, detail = run_oracle(task, resp_txt)
            return {"id": task["id"], "pass": ok, "detail": detail[:240], "usage": usage}
        except Exception as e:
            return {"id": task["id"], "pass": False, "detail": f"err:{e}", "usage": {}}

    with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as ex:
        results = list(ex.map(_one, tasks))

    passed = sum(1 for r in results if r["pass"])
    total = len(results)
    rate = round(100.0 * passed / max(1, total), 2)
    return {"mode": mode, "split": split, "passed": passed, "total": total, "pass_rate": rate, "results": results}


def cmd_eval(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    incoda_text = (pack_dir / "INCODA.md").read_text(encoding="utf-8")

    base_res = eval_pack_split(pack_dir, args.split, None, limit=args.limit)
    adap_res = eval_pack_split(pack_dir, args.split, incoda_text, limit=args.limit)
    lift_pp = round(adap_res["pass_rate"] - base_res["pass_rate"], 2)

    receipt = {
        "schema": "mogos.incoda-eval/1",
        "ts": utc_iso(),
        "slug": args.slug,
        "split": args.split,
        "model": MODEL_ID,
        "byte0_sha256": sha256_file(pack_dir / "INCODA.md"),
        "baseline": base_res,
        "adapted": adap_res,
        "lift_pp": lift_pp,
    }
    (pack_dir / "EVAL-RECEIPT.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    man_p = pack_dir / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8"))
    m = man.setdefault("metrics", {})
    if args.split == "dev":
        m["baseline_dev_pass"] = base_res["pass_rate"]
        m["adapted_dev_pass"] = adap_res["pass_rate"]
    else:
        m["baseline_unseen_pass"] = base_res["pass_rate"]
        m["adapted_unseen_pass"] = adap_res["pass_rate"]
    m["lift_pp"] = lift_pp
    m["last_eval_ts"] = receipt["ts"]
    if adap_res["pass_rate"] >= 90.0 or lift_pp >= 5.0:
        man["status"] = "verified"
    man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "slug": args.slug,
        "split": args.split,
        "baseline_pass": f"{base_res['passed']}/{base_res['total']} ({base_res['pass_rate']}%)",
        "adapted_pass": f"{adap_res['passed']}/{adap_res['total']} ({adap_res['pass_rate']}%)",
        "lift_pp": lift_pp,
    }, indent=2))
    return 0


def cmd_climb(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    incoda_p = pack_dir / "INCODA.md"
    cur_text = incoda_p.read_text(encoding="utf-8")

    cur_dev = eval_pack_split(pack_dir, "dev", cur_text)
    print(f"[climb] {args.slug} round 0 dev={cur_dev['passed']}/{cur_dev['total']} ({cur_dev['pass_rate']}%)", flush=True)

    for rnd in range(1, args.rounds + 1):
        fails = [r for r in cur_dev["results"] if not r["pass"]]
        if not fails:
            print(f"[climb] {args.slug} dev already 100%!", flush=True)
            break
        fail_summary = "\n".join(f"- {f['id']}: {f['detail']}" for f in fails[:6])
        prompt = (
            f"Tighten the InCoDa byte-0 adaptation pack below to fix ONLY the observed mechanical oracle failures on dev.\n"
            f"HARD CONSTRAINTS:\n"
            f"1. Keep line 1 starting with `[INCODA-PREFIX:` and final line `[INCODA-END]`.\n"
            f"2. Total length MUST stay <= 2,400 tokens (<= 9,600 bytes).\n"
            f"3. Zero timestamps, zero UUIDs, zero /data/ paths, zero U+2014 em dashes.\n"
            f"4. Return ONLY the full updated INCODA.md text (no extra prose outside fences).\n\n"
            f"Observed mechanical failures:\n{fail_summary}\n\n"
            f"Current INCODA.md:\n{cur_text}"
        )
        cand_raw, _ = call_ember_eval(None, prompt, args.slug, f"climb-r{rnd}", f"incoda-climb-{args.slug}")
        cand = cand_raw.replace("\u2014", " - ")
        s_i = cand.find("[INCODA-PREFIX:")
        e_i = cand.rfind("[INCODA-END]")
        if s_i != -1 and e_i != -1 and e_i > s_i:
            cand = cand[s_i : e_i + len("[INCODA-END]")].strip() + "\n"
        else:
            cand = extract_code_block(cand, ("markdown", "md", "text", "")).strip() + "\n"
        if not cand.startswith("[INCODA-PREFIX:") or not cand.strip().endswith("[INCODA-END]") or est_tokens(cand) > TOKEN_CEILING:
            print(f"[climb] round {rnd} rejected candidate (format/token guard)", flush=True)
            continue
        cand_dev = eval_pack_split(pack_dir, "dev", cand)
        print(f"[climb] round {rnd} cand dev={cand_dev['passed']}/{cand_dev['total']} ({cand_dev['pass_rate']}%)", flush=True)
        if cand_dev["pass_rate"] > cur_dev["pass_rate"]:
            # Verify non-regression on sealed unseen split before promoting!
            cur_unseen = eval_pack_split(pack_dir, "unseen", cur_text)
            cand_unseen = eval_pack_split(pack_dir, "unseen", cand)
            print(f"[climb] round {rnd} unseen cur={cur_unseen['pass_rate']}% cand={cand_unseen['pass_rate']}%", flush=True)
            if cand_unseen["pass_rate"] >= cur_unseen["pass_rate"]:
                incoda_p.write_text(cand, encoding="utf-8")
                cur_text = cand
                cur_dev = cand_dev
                validate_pack(pack_dir, fix_hashes=True)
                print(f"[climb] PROMOTED round {rnd} for {args.slug}!", flush=True)
    return 0


def cmd_synth(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    prompt = (
        f"Create a complete MOGOS InCoDa (`mogos.incoda/1`) byte-0 adaptation pack for slug `{args.slug}`.\n"
        f"Domain: {args.domain}\nOracle kind: {args.oracle}\n"
        f"Rules: line 1 MUST be `[INCODA-PREFIX: {args.slug} | v1.0.0 | IMMUTABLE | PINNED_BYTE_0]`, "
        f"final line MUST be `[INCODA-END]`, <= 2,000 tokens, dense laws + exact traps + 2 golden worked examples, "
        f"zero timestamps/UUIDs/em-dashes. Return ONLY the INCODA.md content."
    )
    txt, _ = call_ember_eval(None, prompt, args.slug, "synth", f"incoda-synth-{args.slug}")
    body = extract_code_block(txt, ("markdown", "md", "")).replace("\u2014", " - ").strip() + "\n"
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "bench").mkdir(exist_ok=True)
    (pack_dir / "INCODA.md").write_text(body, encoding="utf-8")
    man = {
        "schema": "mogos.incoda/1",
        "id": f"incoda_{uuidv7_hex()}",
        "slug": args.slug,
        "title": args.domain[:80],
        "version": "1.0.0",
        "domain": args.slug.replace("-", "_"),
        "oracle_kind": args.oracle,
        "target_models": [MODEL_ID],
        "token_budget": TOKEN_CEILING,
        "actual_tokens_est": est_tokens(body),
        "byte0_sha256": sha256_file(pack_dir / "INCODA.md"),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
        "metrics": {},
        "used_by": [],
    }
    (pack_dir / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    print(f"Synthesized {pack_dir} ({man['actual_tokens_est']} est tokens)")
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    """Compile modular layers/*.md into one continuous byte-0 immutable INCODA.md CachePack."""
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    layers_dir = pack_dir / "layers"
    if not layers_dir.is_dir():
        print(f"FAIL: missing {layers_dir}", file=sys.stderr)
        return 2
    man_p = pack_dir / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8"))
    ver = str(man.get("version") or "2.0.0")
    tier = str(man.get("tier") or "full")
    layer_files = sorted(p for p in layers_dir.glob("*.md") if p.is_file())
    if not layer_files:
        print(f"FAIL: no *.md layers in {layers_dir}", file=sys.stderr)
        return 2
    parts = [f"[INCODA-PREFIX: {args.slug} | v{ver} | tier={tier} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"]
    for lf in layer_files:
        txt = lf.read_text(encoding="utf-8").replace("\u2014", " - ").strip()
        parts.append(f"\n<!-- LAYER: {lf.name} -->\n{txt}")
    parts.append("\n[INCODA-END]\n")
    compiled = "\n".join(parts)
    incoda_p = pack_dir / "INCODA.md"
    incoda_p.write_text(compiled, encoding="utf-8")
    errs, summ = validate_pack(pack_dir, fix_hashes=True)
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(f"PACKED {args.slug} ({len(layer_files)} layers -> {summ['tokens_est']} est tokens, sha={summ['byte0_sha256'][:12]})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="IncodaFab: MOGOS In-Context Adaptation Factory (v2)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate")
    p_val.add_argument("--root", default="00-CORE/incodas")
    p_val.add_argument("--fix-hashes", action="store_true")
    p_val.add_argument("--min-packs", type=int, default=1)

    p_pk = sub.add_parser("pack")
    p_pk.add_argument("--slug", required=True)
    p_pk.add_argument("--root", default="00-CORE/incodas")

    p_ev = sub.add_parser("eval")
    p_ev.add_argument("--slug", required=True)
    p_ev.add_argument("--split", choices=("dev", "unseen"), default="dev")
    p_ev.add_argument("--root", default="00-CORE/incodas")
    p_ev.add_argument("--limit", type=int, default=0)

    p_cl = sub.add_parser("climb")
    p_cl.add_argument("--slug", required=True)
    p_cl.add_argument("--rounds", type=int, default=2)
    p_cl.add_argument("--root", default="00-CORE/incodas")

    p_sy = sub.add_parser("synth")
    p_sy.add_argument("--slug", required=True)
    p_sy.add_argument("--domain", required=True)
    p_sy.add_argument("--oracle", default="python_exec")
    p_sy.add_argument("--root", default="00-CORE/incodas")

    args = ap.parse_args()
    if args.cmd == "validate":
        return cmd_validate(args)
    if args.cmd == "pack":
        return cmd_pack(args)
    if args.cmd == "eval":
        return cmd_eval(args)
    if args.cmd == "climb":
        return cmd_climb(args)
    if args.cmd == "synth":
        return cmd_synth(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
