#!/usr/bin/env python3
"""Train SiDoRA (mogos.sidora/1) adapters for all 18 InCoDas on ink2mini and cpm5-15
and evaluate 1:1 against Ember 1.1 + InCoDa on identical bench/unseen.jsonl oracles.

Run on shared RTX 4090 (24 GB) or RTX 5090 (32 GB):
  python3 sidora/train_and_eval_1v1.py \
    --base-model ink2mini --model-path /cache/inkling-2-mini-dense-only \
    --slugs all --epochs 3 --rank 16 --use-dora

  python3 sidora/train_and_eval_1v1.py \
    --base-model cpm5-15 --model-path openbmb/MiniCPM5-15B-A2.5B \
    --slugs all --epochs 3 --rank 16 --use-dora

Use --scoreboard-only on CPU (nl-5) to aggregate existing Ember InCoDa unseen baselines
and any completed SiDoRA 1:1 receipts into one canonical comparison matrix.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import incodafab  # noqa: E402


def wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def load_ember_baseline_matrix(root: pathlib.Path) -> list[dict]:
    rows = []
    for mpath in sorted(root.glob("*/manifest.json")):
        pdir = mpath.parent
        slug = pdir.name
        m = json.loads(mpath.read_text(encoding="utf-8"))
        unseen_p = pdir / "EVAL-RECEIPT-unseen.json"
        dev_p = pdir / "EVAL-RECEIPT-dev.json"
        rec = json.loads(unseen_p.read_text(encoding="utf-8")) if unseen_p.exists() else (
            json.loads(dev_p.read_text(encoding="utf-8")) if dev_p.exists() else {}
        )
        split_used = "unseen" if unseen_p.exists() else ("dev" if dev_p.exists() else "none")
        base_ok = rec.get("baseline", {}).get("passed")
        adap_ok = rec.get("adapted", {}).get("passed")
        total = rec.get("task_count") or rec.get("baseline", {}).get("total") or 0

        sidora_arms = {}
        for bm in ("ink2mini", "cpm5-15"):
            sp = root / "sidora" / "adapters" / slug / bm / "EVAL-1V1-unseen.json"
            if sp.exists():
                sd = json.loads(sp.read_text(encoding="utf-8"))
                sidora_arms[bm] = {
                    "base_pass": sd.get("base_pass"),
                    "sidora_pass": sd.get("sidora_pass"),
                    "lift_pp": sd.get("lift_pp"),
                    "verdict": sd.get("verdict"),
                }

        rows.append(
            {
                "slug": slug,
                "status": m.get("status", "candidate"),
                "incoda_tokens": m.get("est_tokens") or m.get("token_estimate") or 0,
                "ember_split": split_used,
                "ember_baseline_pass": f"{base_ok}/{total}" if base_ok is not None else "pending",
                "ember_incoda_pass": f"{adap_ok}/{total}" if adap_ok is not None else "pending",
                "ember_lift_pp": rec.get("lift_pp"),
                "sidora_ink2mini": sidora_arms.get("ink2mini", "pending_gpu_run"),
                "sidora_cpm5_15": sidora_arms.get("cpm5-15", "pending_gpu_run"),
            }
        )
    return rows


def train_and_eval_gpu(args: argparse.Namespace) -> int:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU required for SiDoRA training; run on shared RTX 4090/5090 or use --scoreboard-only.")

    gpu_name = torch.cuda.get_device_name(0)
    print(f"[SiDoRA] GPU={gpu_name} base={args.base_model} model={args.model_path} rank={args.rank} dora={args.use_dora}")

    bnb_cfg = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
    )
    tok = AutoTokenizer.from_pretrained(args.model_path, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    base_model = AutoModelForCausalLM.from_pretrained(
        args.model_path,
        quantization_config=bnb_cfg,
        device_map="auto",
        trust_remote_code=True,
    )

    root = pathlib.Path(args.root)
    corpus_dir = pathlib.Path(args.corpus_dir)
    slugs = (
        sorted(p.parent.name for p in root.glob("*/manifest.json"))
        if args.slugs == "all"
        else [s.strip() for s in args.slugs.split(",") if s.strip()]
    )

    for slug in slugs:
        train_path = corpus_dir / f"{slug}.train.jsonl"
        unseen_path = root / slug / "bench" / "unseen.jsonl"
        if not train_path.exists() or not unseen_path.exists():
            print(f"[SiDoRA] skip {slug}: missing train or unseen.jsonl")
            continue

        unseen_tasks = [json.loads(l) for l in unseen_path.read_text().splitlines() if l.strip()]
        train_rows = [json.loads(l) for l in train_path.read_text().splitlines() if l.strip()]

        def generate_one(model, prompt: str) -> str:
            msgs = [
                {"role": "system", "content": f"You are a specialist for MOGOS domain: {slug}."},
                {"role": "user", "content": prompt},
            ]
            text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            inputs = tok(text, return_tensors="pt").to(model.device)
            with torch.no_grad():
                out = model.generate(
                    **inputs,
                    max_new_tokens=args.max_new_tokens,
                    do_sample=False,
                    pad_token_id=tok.eos_token_id,
                )
            gen = out[0][inputs["input_ids"].shape[1] :]
            return tok.decode(gen, skip_special_tokens=True)

        # Arm 1: Base model (adapter OFF)
        base_pass = 0
        base_details = []
        for task in unseen_tasks:
            resp = generate_one(base_model, task["prompt"])
            ok, detail = incodafab.run_oracle(task, resp)
            base_pass += int(ok)
            base_details.append({"id": task["id"], "passed": ok, "detail": detail})

        # Train SiDoRA adapter on dev-only corpus
        lcfg = LoraConfig(
            r=args.rank,
            lora_alpha=args.rank * 2,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            lora_dropout=0.05,
            bias="none",
            task_type="CAUSAL_LM",
            use_dora=args.use_dora,
        )
        peft_model = get_peft_model(base_model, lcfg)
        opt = torch.optim.AdamW(peft_model.parameters(), lr=args.lr)
        peft_model.train()
        t0 = time.time()
        for _ep in range(args.epochs):
            for row in train_rows:
                txt = tok.apply_chat_template(row["messages"], tokenize=False)
                enc = tok(txt, return_tensors="pt", truncation=True, max_length=args.max_seq_len).to(peft_model.device)
                enc["labels"] = enc["input_ids"].clone()
                loss = peft_model(**enc).loss
                loss.backward()
                opt.step()
                opt.zero_grad()
        train_s = round(time.time() - t0, 2)
        peft_model.eval()

        # Arm 2: SiDoRA adapter ON (zero InCoDa prompt tokens!)
        sidora_pass = 0
        sidora_details = []
        for task in unseen_tasks:
            resp = generate_one(peft_model, task["prompt"])
            ok, detail = incodafab.run_oracle(task, resp)
            sidora_pass += int(ok)
            sidora_details.append({"id": task["id"], "passed": ok, "detail": detail})

        n = max(1, len(unseen_tasks))
        lift_pp = round(((sidora_pass - base_pass) / n) * 100.0, 2)
        out_dir = root / "sidora" / "adapters" / slug / args.base_model
        out_dir.mkdir(parents=True, exist_ok=True)
        peft_model.save_pretrained(str(out_dir))

        receipt = {
            "schema": "mogos.sidora-eval-1v1/1",
            "ts": datetime.now(timezone.utc).isoformat(),
            "slug": slug,
            "base_model": args.base_model,
            "model_path": args.model_path,
            "gpu": gpu_name,
            "decomposition": "dora" if args.use_dora else "lora",
            "rank": args.rank,
            "epochs": args.epochs,
            "train_examples": len(train_rows),
            "train_s": train_s,
            "unseen_tasks": len(unseen_tasks),
            "base_pass": f"{base_pass}/{len(unseen_tasks)}",
            "sidora_pass": f"{sidora_pass}/{len(unseen_tasks)}",
            "base_wilson_95": wilson_ci(base_pass, len(unseen_tasks)),
            "sidora_wilson_95": wilson_ci(sidora_pass, len(unseen_tasks)),
            "lift_pp": lift_pp,
            "verdict": "VERIFIED" if sidora_pass > base_pass else "CANDIDATE",
            "base_details": base_details,
            "sidora_details": sidora_details,
        }
        (out_dir / "EVAL-1V1-unseen.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        print(f"[SiDoRA] {slug} ({args.base_model}): {base_pass}/{n} -> {sidora_pass}/{n} ({lift_pp:+.2f}pp) in {train_s}s")

        # Unload adapter cleanly before next slug
        base_model = peft_model.unload()
        torch.cuda.empty_cache()

    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/data/.worktrees/incodas-main")
    ap.add_argument("--corpus-dir", default="/data/tmp/emberfab/sidora-corpus")
    ap.add_argument("--base-model", choices=["ink2mini", "cpm5-15"], default="ink2mini")
    ap.add_argument("--model-path", default="/cache/inkling-2-mini-dense-only")
    ap.add_argument("--slugs", default="all")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--max-seq-len", type=int, default=4096)
    ap.add_argument("--max-new-tokens", type=int, default=2048)
    ap.add_argument("--use-dora", action="store_true", default=True)
    ap.add_argument("--scoreboard-only", action="store_true")
    args = ap.parse_args()

    if not args.scoreboard_only:
        rc = train_and_eval_gpu(args)
        if rc != 0:
            return rc

    root = pathlib.Path(args.root)
    matrix = load_ember_baseline_matrix(root)
    out = {
        "schema": "mogos.sidora-vs-incoda-scoreboard/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_packs": len(matrix),
        "matrix": matrix,
    }
    out_path = root / "sidora" / "SCOREBOARD-1V1.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"SIDORA_SCOREBOARD_WRITTEN packs={len(matrix)} path={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
