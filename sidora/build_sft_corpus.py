#!/usr/bin/env python3
"""Build zero-leakage SFT training corpora for all 18 MOGOS InCoDas (mogos.sidora/1).

Extracts ONLY:
  1. Distilled rules, skills, tools, and contrastive exemplars from layers/00..04 (or INCODA.md).
  2. Oracle-verified dev solutions from EVAL-RECEIPT-dev.json (adapted passing trajectories only).

STRICT LEAKAGE FENCE:
  Hashes every prompt in bench/unseen.jsonl and refuses any training row with
  exact hash match OR trigram Jaccard similarity >= 0.70 against any unseen task.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
from datetime import datetime, timezone


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def trigrams(s: str) -> set[str]:
    t = norm_text(s)
    if len(t) < 3:
        return {t} if t else set()
    return {t[i : i + 3] for i in range(len(t) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def load_jsonl(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def build_pack_corpus(pack_dir: pathlib.Path) -> dict:
    slug = pack_dir.name
    unseen_rows = load_jsonl(pack_dir / "bench" / "unseen.jsonl")
    unseen_hashes = {hashlib.sha256(norm_text(r.get("prompt", "")).encode()).hexdigest() for r in unseen_rows}
    unseen_tris = [trigrams(r.get("prompt", "")) for r in unseen_rows]

    def is_leaked(prompt: str) -> bool:
        h = hashlib.sha256(norm_text(prompt).encode()).hexdigest()
        if h in unseen_hashes:
            return True
        pt = trigrams(prompt)
        return any(jaccard(pt, ut) >= 0.70 for ut in unseen_tris)

    examples: list[dict] = []
    leaked_blocked = 0

    # 1. Layer-derived rule/skill/exemplar SFT pairs
    incoda_md = pack_dir / "INCODA.md"
    incoda_text = incoda_md.read_text(encoding="utf-8") if incoda_md.exists() else ""
    layers_dir = pack_dir / "layers"
    if layers_dir.exists():
        for lf in sorted(layers_dir.glob("*.md")):
            body = lf.read_text(encoding="utf-8").strip()
            if not body:
                continue
            prompt = f"Apply the MOGOS {slug} specification ({lf.stem}) cleanly and state its non-negotiable engineering invariants."
            if is_leaked(prompt):
                leaked_blocked += 1
                continue
            examples.append(
                {
                    "slug": slug,
                    "source": f"layers/{lf.name}",
                    "messages": [
                        {"role": "system", "content": f"You are a specialist trained via MOGOS SiDoRA for domain: {slug}."},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": body},
                    ],
                }
            )
    elif incoda_text:
        prompt = f"Internalize and reproduce the complete MOGOS {slug} operating laws, fences, and exemplars."
        if not is_leaked(prompt):
            examples.append(
                {
                    "slug": slug,
                    "source": "INCODA.md",
                    "messages": [
                        {"role": "system", "content": f"You are a specialist trained via MOGOS SiDoRA for domain: {slug}."},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": incoda_text},
                    ],
                }
            )

    # 2. Oracle-verified dev trajectories from EVAL-RECEIPT-dev.json (never unseen!)
    dev_receipt = pack_dir / "EVAL-RECEIPT-dev.json"
    dev_tasks = {r.get("id"): r for r in load_jsonl(pack_dir / "bench" / "dev.jsonl")}
    if dev_receipt.exists():
        d = json.loads(dev_receipt.read_text(encoding="utf-8"))
        for r in d.get("adapted", {}).get("results", []):
            if not r.get("passed"):
                continue
            tid = r.get("id")
            prompt = (dev_tasks.get(tid) or {}).get("prompt", "")
            response = r.get("response") or r.get("output") or ""
            if not prompt or not response:
                continue
            if is_leaked(prompt):
                leaked_blocked += 1
                continue
            examples.append(
                {
                    "slug": slug,
                    "source": f"dev_verified:{tid}",
                    "messages": [
                        {"role": "system", "content": f"You are a specialist trained via MOGOS SiDoRA for domain: {slug}."},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": response},
                    ],
                }
            )

    return {
        "slug": slug,
        "unseen_count": len(unseen_rows),
        "train_examples": len(examples),
        "leaked_blocked": leaked_blocked,
        "examples": examples,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/data/.worktrees/incodas-main")
    ap.add_argument("--out-dir", default="/data/tmp/emberfab/sidora-corpus")
    args = ap.parse_args()

    root = pathlib.Path(args.root)
    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    packs = sorted(p.parent for p in root.glob("*/manifest.json"))
    summary = {
        "schema": "mogos.sidora-corpus/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_packs": len(packs),
        "total_train_examples": 0,
        "total_unseen_tasks": 0,
        "total_leaked_blocked": 0,
        "packs": [],
    }

    all_rows_path = out_dir / "all_18_incodas_train.jsonl"
    with all_rows_path.open("w", encoding="utf-8") as all_fh:
        for pack_dir in packs:
            res = build_pack_corpus(pack_dir)
            slug = res["slug"]
            pack_out = out_dir / f"{slug}.train.jsonl"
            with pack_out.open("w", encoding="utf-8") as fh:
                for row in res["examples"]:
                    line = json.dumps(row, ensure_ascii=False)
                    fh.write(line + "\n")
                    all_fh.write(line + "\n")
            summary["total_train_examples"] += res["train_examples"]
            summary["total_unseen_tasks"] += res["unseen_count"]
            summary["total_leaked_blocked"] += res["leaked_blocked"]
            summary["packs"].append(
                {
                    "slug": slug,
                    "train_examples": res["train_examples"],
                    "unseen_tasks": res["unseen_count"],
                    "leaked_blocked": res["leaked_blocked"],
                    "train_file": str(pack_out),
                }
            )

    manifest_path = out_dir / "corpus_manifest.json"
    manifest_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"SIDORA_CORPUS_READY packs={summary['total_packs']} "
        f"train_examples={summary['total_train_examples']} "
        f"unseen_sealed={summary['total_unseen_tasks']} "
        f"leaked_blocked={summary['total_leaked_blocked']} "
        f"manifest={manifest_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
