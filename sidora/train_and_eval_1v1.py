#!/usr/bin/env python3
"""Train SiDoRA (mogos.sidora/1) adapters for all InCoDa packs on ink2mini and cpm5-15
and evaluate 1:1 against Ember 1.1 + InCoDa on identical bench/unseen.jsonl oracles.

Determinism contract: pack discovery is sorted, explicit slug lists are
stably deduplicated in first-seen order, training rows are consumed in
corpus file order every epoch (never shuffled), and generation is greedy.
The --seed value is validated, recorded in receipts/scoreboards, and used
to seed the stdlib and torch RNGs (adapter init and dropout) when torch is
available, so identical inputs and seed reproduce identical ordering.
No step relies on hash iteration order or wall-clock ordering.

Run on RTX 4090 / RTX 5090 / RTX PRO 6000:
  python3 sidora/train_and_eval_1v1.py \
    --base-model cpm5-15 --model-path openbmb/MiniCPM5-15B-A2.5B \
    --slugs all --epochs 5 --rank 16 --use-dora --resume

  python3 sidora/train_and_eval_1v1.py \
    --base-model ink2mini --model-path thinkingmachines/Inkling-2-Mini \
    --slugs all --epochs 5 --rank 16 --use-dora --resume

Use --scoreboard-only on CPU (nl-5) to aggregate existing Ember InCoDa unseen baselines
and any completed SiDoRA 1:1 receipts into one canonical comparison matrix, optionally
re-scoring saved raw responses with local binaries (--rescore-local).
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import random
import re
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_ROOT = ROOT
DEFAULT_CORPUS_DIR = ROOT / "sidora" / "corpus"
sys.path.insert(0, str(ROOT / "tools"))
try:
    import incodafab  # noqa: E402
except ImportError:  # --help and --scoreboard-only must work without the oracle module
    incodafab = None  # type: ignore[assignment]

_ABS_PATH_RE = re.compile(r"(?<![\w.:/-])/[^\s'\"():,\]]+")

DEFAULT_SEED = 0


def _seed_value_ok(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def apply_seed(seed: int) -> int:
    """Seed stdlib (and any already-imported numpy) RNGs, return the seed.

    Torch seeding happens in train_and_eval_gpu where torch is required;
    this helper covers the CPU/stdlib surface (and lets callers and
    tests verify seed handling without torch).  Numpy is seeded only if
    the caller already imported it (`sys.modules` check), so no new
    dependency is introduced and imports stay lazy.
    """
    if not _seed_value_ok(seed):
        raise ValueError("seed must be an integer")
    random.seed(seed)
    _np = sys.modules.get("numpy")
    if _np is not None:
        try:
            _np.random.seed(seed % (2**32))
        except Exception:
            pass
    return seed


def _dump_json_sorted(obj: object, indent: int = 2) -> str:
    """Serialize JSON with sorted keys and a stable trailing newline."""
    return json.dumps(obj, indent=indent, sort_keys=True, ensure_ascii=False) + "\n"


def _write_json_sorted(path: pathlib.Path, obj: object) -> None:
    """Atomically write sorted JSON (temp file in same dir, then rename).

    A failed write therefore leaves no partial artifact at ``path``.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(_dump_json_sorted(obj), encoding="utf-8")
        tmp.replace(path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _resolve_root(value) -> pathlib.Path:
    raw = str(value or "").strip()
    if not raw:
        return DEFAULT_ROOT
    p = pathlib.Path(raw)
    return p if p.is_absolute() else (pathlib.Path.cwd() / p)


def _resolve_corpus_dir(value) -> pathlib.Path:
    raw = str(value or "").strip()
    if not raw:
        return DEFAULT_CORPUS_DIR
    p = pathlib.Path(raw)
    # Legacy absolute default and any absolute path are kept verbatim when
    # explicitly supplied; only missing/relative values are anchored.
    return p if p.is_absolute() else (pathlib.Path.cwd() / p)


def load_jsonl_rows(path: pathlib.Path) -> list[dict]:
    """Load JSONL rows in file order, failing fast on malformed input.

    Raises ValueError naming the basename and line (never the absolute
    path or raw line content) so callers can abort with no partial
    artifacts instead of silently training on truncated data.
    """
    p = pathlib.Path(path)
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
    rows: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSONL at {p.name}:{lineno}: {exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"expected a JSON object at {p.name}:{lineno}")
        rows.append(row)
    return rows


def resolve_slugs(root: pathlib.Path, slugs_arg: str) -> list[str]:
    """Resolve the slug list deterministically.

    ``all`` discovers pack manifests in sorted slug order. An explicit
    comma list keeps first-seen order with duplicates removed stably, so
    repeated slugs are never trained twice and ordering never depends on
    set iteration order.
    """
    if not isinstance(slugs_arg, str) or not slugs_arg.strip():
        raise ValueError("--slugs must be a non-empty string: use 'all' or a comma-separated slug list")
    root_path = pathlib.Path(root)
    if slugs_arg.strip() == "all":
        return sorted(p.parent.name for p in root_path.glob("*/manifest.json"))
    slugs: list[str] = []
    seen: set[str] = set()
    for raw in slugs_arg.split(","):
        slug = raw.strip()
        if slug and slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    if not slugs:
        raise ValueError("--slugs must name at least one pack slug (or 'all')")
    return slugs


def validate_args(args: argparse.Namespace) -> None:
    """Fail early with clear errors on invalid scalar args and paths.

    Raises ValueError naming the offending flag (no absolute paths).
    Scoreboard-only mode only needs a valid root; GPU mode additionally
    needs a corpus directory, a model path, and sane training bounds.
    """
    if not _seed_value_ok(getattr(args, "seed", DEFAULT_SEED)):
        raise ValueError("--seed must be an integer")
    # Defaults mirror the parser defaults so a partial namespace (tests,
    # embeddings) validates the same way the CLI does; present-but-invalid
    # values always fail.  Bools are rejected explicitly (bool is an
    # ``int`` subclass and would otherwise pass ``int(True) == 1``).
    for _name, _default, _low in (
        ("rank", 16, 1),
        ("epochs", 12, 1),
        ("min_steps", 60, 0),
        ("max_seq_len", 4096, 1),
        ("max_new_tokens", 4096, 1),
    ):
        _val = getattr(args, _name, _default)
        _label = f"--{_name.replace('_', '-')}"
        _requirement = "positive integer" if _low else "non-negative integer"
        if isinstance(_val, bool):
            raise ValueError(f"{_label} must be a {_requirement}")
        try:
            _num = int(_val)
        except (TypeError, ValueError):
            raise ValueError(f"{_label} must be a {_requirement}") from None
        if _num < _low:
            raise ValueError(f"{_label} must be a {_requirement}")
    _lr = getattr(args, "lr", 3e-4)
    if isinstance(_lr, bool):
        raise ValueError("--lr must be a positive number")
    try:
        _lr_num = float(_lr)
    except (TypeError, ValueError):
        raise ValueError("--lr must be a positive number") from None
    if _lr_num <= 0:
        raise ValueError("--lr must be a positive number")
    if not str(getattr(args, "model_path", "openbmb/MiniCPM5-15B-A2.5B") or "").strip():
        raise ValueError("--model-path must be a non-empty model id or local path")
    if not str(getattr(args, "slugs", "all") or "").strip():
        raise ValueError("--slugs must be a non-empty string: use 'all' or a comma-separated slug list")
    # Missing/empty root or corpus-dir fall back to script-anchored
    # defaults (never cwd-relative, never a hardcoded absolute path).
    # An explicitly supplied path that does not exist fails fast so GPU
    # mode creates no partial artifacts for missing data.  Note: the
    # default corpus dir (sidora/corpus) may not exist until built; in
    # GPU mode a missing corpus dir is an error, matching prior behaviour
    # for explicit paths and preventing silent empty training.
    raw_root = str(getattr(args, "root", "") or "").strip()
    root = DEFAULT_ROOT if not raw_root else _resolve_root(raw_root)
    if not root.is_dir():
        raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
    if not getattr(args, "scoreboard_only", False):
        raw_corpus = str(getattr(args, "corpus_dir", "") or "").strip()
        corpus_dir = _resolve_corpus_dir(raw_corpus)
        if not corpus_dir.is_dir():
            raise ValueError(
                "--corpus-dir must be an existing directory containing "
                "<slug>.train.jsonl files (build it first with sidora/build_sft_corpus.py)"
            )


def _display_token(value: str) -> str:
    """Return a log/receipt-safe form of a path or identifier.

    Hub model identifiers (no leading slash) are returned unchanged. Absolute
    paths under the repo become repo-relative; other absolute paths reduce to
    their basename so private host prefixes never leak into logs or receipts.
    """
    text = str(value)
    p = pathlib.Path(text)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(ROOT).as_posix()
        except (OSError, ValueError):
            return p.name
    return text


def _sanitize_message(text: str) -> str:
    """Collapse an error message to one deterministic, path-free line."""
    msg = str(text).strip() or "unknown error"
    for prefix in (str(ROOT), str(pathlib.Path.cwd())):
        if prefix and prefix != "/":
            msg = msg.replace(prefix + "/", "").replace(prefix, ".")
    msg = _ABS_PATH_RE.sub(lambda m: pathlib.Path(m.group(0)).name, msg)
    return " ".join(msg.split())


def _require_incodafab():
    if incodafab is None:
        raise RuntimeError(
            "missing required local module: incodafab (expected tools/incodafab.py "
            "next to this script; --help and --scoreboard-only do not need it)"
        )
    return incodafab


def wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def rescore_saved_receipts(root: pathlib.Path) -> int:
    """Re-run mechanical oracles on saved raw responses (e.g. for unic/dune packs on nl-5)."""
    oracle = _require_incodafab()
    updated = 0
    for rec_path in sorted(root.glob("sidora/adapters/*/*/EVAL-1V1-unseen.json")):
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        slug = rec.get("slug") or rec_path.parent.parent.name
        unseen_path = root / slug / "bench" / "unseen.jsonl"
        if not unseen_path.exists():
            continue
        tasks_by_id = {
            t["id"]: t
            for t in (
                json.loads(line)
                for line in unseen_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        }
        changed = False
        for arm_key, count_key, ci_key in (
            ("base_details", "base_pass", "base_wilson_95"),
            ("sidora_details", "sidora_pass", "sidora_wilson_95"),
        ):
            details = rec.get(arm_key) or []
            if not details or not any("response" in d for d in details):
                continue
            passed = 0
            for d in details:
                task = tasks_by_id.get(d.get("id"))
                if task is not None and isinstance(d.get("response"), str):
                    ok, info = oracle.run_oracle(task, d["response"])
                    if bool(d.get("passed")) != bool(ok) or d.get("detail") != info:
                        d["passed"] = bool(ok)
                        d["detail"] = info
                        changed = True
                passed += int(bool(d.get("passed")))
            n = len(details)
            rec[count_key] = f"{passed}/{n}"
            rec[ci_key] = wilson_ci(passed, n)

        if changed:
            bp = int(str(rec["base_pass"]).split("/")[0])
            sp = int(str(rec["sidora_pass"]).split("/")[0])
            n = max(1, int(str(rec["sidora_pass"]).split("/")[1]))
            rec["lift_pp"] = round(((sp - bp) / n) * 100.0, 2)
            rec["verdict"] = "VERIFIED" if sp > bp else "CANDIDATE"
            rec["rescored_local_at"] = datetime.now(timezone.utc).isoformat()
            _write_json_sorted(rec_path, rec)
            updated += 1
    return updated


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
        for bm in ("cpm5-15", "ink2mini"):
            sp = root / "sidora" / "adapters" / slug / bm / "EVAL-1V1-unseen.json"
            if sp.exists():
                sd = json.loads(sp.read_text(encoding="utf-8"))
                sidora_arms[bm] = {
                    "base_pass": sd.get("base_pass"),
                    "sidora_pass": sd.get("sidora_pass"),
                    "lift_pp": sd.get("lift_pp"),
                    "decomposition": sd.get("decomposition"),
                    "train_s": sd.get("train_s"),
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


def load_base_model(model_path: str, use_4bit: bool):
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError(
            "missing required dependency: torch "
            "(install the GPU training stack, or use --scoreboard-only on CPU)"
        ) from exc
    try:
        from transformers import (
            AutoConfig,
            AutoModelForCausalLM,
            AutoModelForImageTextToText,
            AutoTokenizer,
            BitsAndBytesConfig,
        )
    except ImportError as exc:
        raise RuntimeError(
            "missing required dependency: transformers "
            "(install the GPU training stack, or use --scoreboard-only on CPU)"
        ) from exc

    cfg = AutoConfig.from_pretrained(model_path, trust_remote_code=True)
    tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    has_prequant = getattr(cfg, "quantization_config", None) is not None
    kwargs: dict = {
        "device_map": {"": 0},
        "trust_remote_code": True,
    }
    if use_4bit and not has_prequant:
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
    else:
        kwargs["dtype"] = torch.bfloat16

    model_type = getattr(cfg, "model_type", "")
    archs = getattr(cfg, "architectures", None) or []
    is_vlm_or_cond = any("ConditionalGeneration" in a for a in archs) or model_type == "inkling2_loop"

    if is_vlm_or_cond:
        model = AutoModelForImageTextToText.from_pretrained(model_path, **kwargs)
    else:
        model = AutoModelForCausalLM.from_pretrained(model_path, **kwargs)
    return model, tok, cfg


def apply_template_safe(tok, messages: list[dict], add_generation_prompt: bool) -> str:
    try:
        return tok.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=add_generation_prompt, enable_thinking=False
        )
    except TypeError:
        return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=add_generation_prompt)


def clean_decoded_response(tok, gen_ids) -> str:
    raw = tok.decode(gen_ids, skip_special_tokens=False)
    if "</think>" in raw:
        raw = raw.split("</think>")[-1]
    for stop_tok in ("<|im_end|>", "<|endoftext|>", "</s>", "<|eot_id|>", "<end_of_turn>"):
        raw = raw.replace(stop_tok, "")
    return raw.strip()


def build_supervised_tokens(tok, messages: list[dict], max_seq_len: int):
    """Mask prompt tokens to -100 so SiDoRA trains purely on assistant completion tokens."""
    full_txt = apply_template_safe(tok, messages, add_generation_prompt=False)
    prompt_msgs = [m for m in messages[:-1]]
    prompt_txt = apply_template_safe(tok, prompt_msgs, add_generation_prompt=True)

    full_ids = tok(full_txt, return_tensors="pt", truncation=True, max_length=max_seq_len)["input_ids"]
    prompt_ids = tok(prompt_txt, return_tensors="pt", truncation=True, max_length=max_seq_len)["input_ids"]

    labels = full_ids.clone()
    p_len = min(prompt_ids.shape[1], max(0, full_ids.shape[1] - 8))
    labels[:, :p_len] = -100
    return full_ids, labels


def train_and_eval_gpu(args: argparse.Namespace) -> int:
    try:
        import torch
    except ImportError as exc:
        print(
            "[SiDoRA] error: missing required dependency: torch "
            "(install the GPU training stack, or use --scoreboard-only on CPU)",
            file=sys.stderr,
            flush=True,
        )
        return 2
    try:
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    except ImportError as exc:
        print(
            "[SiDoRA] error: missing required dependency: peft "
            "(install the GPU training stack, or use --scoreboard-only on CPU)",
            file=sys.stderr,
            flush=True,
        )
        return 2
    oracle = _require_incodafab()

    if not torch.cuda.is_available():
        print(
            "[SiDoRA] error: CUDA GPU required for SiDoRA training; use --scoreboard-only on CPU.",
            file=sys.stderr,
            flush=True,
        )
        return 2

    gpu_name = _sanitize_message(torch.cuda.get_device_name(0))
    free_gb, tot_gb = [round(x / 1e9, 2) for x in torch.cuda.mem_get_info()]
    print(
        f"[SiDoRA] GPU={gpu_name} free={free_gb}/{tot_gb}GB base={args.base_model} "
        f"model={_display_token(args.model_path)} rank={args.rank} epochs={args.epochs} dora={args.use_dora}",
        flush=True,
    )

    base_model, tok, cfg = load_base_model(args.model_path, use_4bit=not args.no_4bit)
    if getattr(base_model, "is_loaded_in_4bit", False) or getattr(base_model, "is_loaded_in_8bit", False):
        base_model = prepare_model_for_kbit_training(base_model, use_gradient_checkpointing=True)
    elif hasattr(base_model, "gradient_checkpointing_enable"):
        base_model.gradient_checkpointing_enable()

    # Freeze base parameters explicitly
    for p in base_model.parameters():
        p.requires_grad = False

    # Explicit seeded determinism: this controls adapter init/dropout RNG
    # and the stdlib RNG. Training rows intentionally stay in corpus file
    # order (no shuffle) and generation stays greedy, so the seed is the
    # only randomness source and it is fully pinned by this call.
    apply_seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    root = _resolve_root(getattr(args, "root", ""))
    corpus_dir = _resolve_corpus_dir(getattr(args, "corpus_dir", ""))
    slugs = resolve_slugs(root, args.slugs)
    print(f"[SiDoRA] Loaded {args.base_model} ({getattr(cfg, 'model_type', '?')}). Target slugs: {len(slugs)}", flush=True)

    for idx, slug in enumerate(slugs, 1):
        out_dir = root / "sidora" / "adapters" / slug / args.base_model
        rec_path = out_dir / "EVAL-1V1-unseen.json"
        if args.resume and rec_path.exists():
            print(f"[SiDoRA] [{idx}/{len(slugs)}] resume-skip {slug} (receipt exists)", flush=True)
            continue

        train_path = corpus_dir / f"{slug}.train.jsonl"
        unseen_path = root / slug / "bench" / "unseen.jsonl"
        if not train_path.exists() or not unseen_path.exists():
            print(f"[SiDoRA] [{idx}/{len(slugs)}] skip {slug}: missing train or unseen.jsonl", flush=True)
            continue

        unseen_tasks = load_jsonl_rows(unseen_path)
        train_rows = load_jsonl_rows(train_path)

        def generate_one(model, prompt: str) -> str:
            msgs = [
                {"role": "system", "content": f"You are a specialist for MOGOS domain: {slug}."},
                {"role": "user", "content": prompt},
            ]
            text = apply_template_safe(tok, msgs, add_generation_prompt=True)
            inputs = tok(text, return_tensors="pt").to(model.device)
            with torch.no_grad():
                out = model.generate(
                    **inputs,
                    max_new_tokens=args.max_new_tokens,
                    do_sample=False,
                    pad_token_id=tok.eos_token_id,
                )
            gen = out[0][inputs["input_ids"].shape[1] :]
            return clean_decoded_response(tok, gen)

        # Arm 1: Base model (adapter OFF)
        t_eval0 = time.time()
        base_model.eval()
        base_pass = 0
        base_details = []
        for task in unseen_tasks:
            resp = generate_one(base_model, task["prompt"])
            ok, detail = incodafab.run_oracle(task, resp)
            base_pass += int(ok)
            base_details.append({"id": task["id"], "passed": bool(ok), "detail": detail, "response": resp})
        base_eval_s = round(time.time() - t_eval0, 2)

        # Arm 2: Train SiDoRA adapter on dev-only corpus
        decomp = "dora" if args.use_dora else "lora"
        try:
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
        except Exception as dora_err:
            print(f"[SiDoRA] DoRA unavailable on {args.base_model} ({dora_err}); falling back to LoRA", flush=True)
            decomp = "lora"
            lcfg = LoraConfig(
                r=args.rank,
                lora_alpha=args.rank * 2,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                lora_dropout=0.05,
                bias="none",
                task_type="CAUSAL_LM",
                use_dora=False,
            )
            peft_model = get_peft_model(base_model, lcfg)

        trainable_params = [p for p in peft_model.parameters() if p.requires_grad]
        opt = torch.optim.AdamW(trainable_params, lr=args.lr, weight_decay=0.01)
        peft_model.train()
        if hasattr(peft_model.config, "use_cache"):
            peft_model.config.use_cache = False
        t0 = time.time()
        last_loss = 0.0
        eff_epochs = max(args.epochs, math.ceil(args.min_steps / max(1, len(train_rows))))
        steps_done = 0
        for _ep in range(eff_epochs):
            ep_loss = 0.0
            for row in train_rows:
                input_ids, labels = build_supervised_tokens(tok, row["messages"], args.max_seq_len)
                input_ids = input_ids.to(peft_model.device)
                labels = labels.to(peft_model.device)
                out = peft_model(input_ids=input_ids, labels=labels)
                loss = out.loss
                loss.backward()
                torch.nn.utils.clip_grad_norm_(trainable_params, 1.0)
                opt.step()
                opt.zero_grad()
                lv = float(loss.detach().cpu().item())
                ep_loss += lv
                last_loss = lv
                steps_done += 1
            mean_ep_loss = ep_loss / max(1, len(train_rows))
            if steps_done >= 20 and mean_ep_loss < 0.08:
                break
        train_s = round(time.time() - t0, 2)
        peft_model.eval()
        if hasattr(peft_model.config, "use_cache"):
            peft_model.config.use_cache = True

        # Arm 2 Eval: SiDoRA adapter ON (zero InCoDa prompt tokens!)
        t_eval1 = time.time()
        sidora_pass = 0
        sidora_details = []
        for task in unseen_tasks:
            resp = generate_one(peft_model, task["prompt"])
            ok, detail = incodafab.run_oracle(task, resp)
            sidora_pass += int(ok)
            sidora_details.append({"id": task["id"], "passed": bool(ok), "detail": detail, "response": resp})
        sidora_eval_s = round(time.time() - t_eval1, 2)

        n = max(1, len(unseen_tasks))
        lift_pp = round(((sidora_pass - base_pass) / n) * 100.0, 2)
        out_dir.mkdir(parents=True, exist_ok=True)
        peft_model.save_pretrained(str(out_dir))

        receipt = {
            "schema": "mogos.sidora-eval-1v1/1",
            "ts": datetime.now(timezone.utc).isoformat(),
            "slug": slug,
            "base_model": args.base_model,
            "model_path": args.model_path,
            "gpu": gpu_name,
            "decomposition": decomp,
            "rank": args.rank,
            "seed": args.seed,
            "epochs": args.epochs,
            "lr": args.lr,
            "train_examples": len(train_rows),
            "final_loss": round(last_loss, 4),
            "train_s": train_s,
            "base_eval_s": base_eval_s,
            "sidora_eval_s": sidora_eval_s,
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
        _write_json_sorted(rec_path, receipt)
        print(
            f"[SiDoRA] [{idx}/{len(slugs)}] {slug} ({args.base_model}/{decomp}): "
            f"{base_pass}/{n} -> {sidora_pass}/{n} ({lift_pp:+.2f}pp) loss={last_loss:.3f} train={train_s}s",
            flush=True,
        )

        # Unload adapter cleanly before next slug
        base_model = peft_model.unload()
        del peft_model, opt
        torch.cuda.empty_cache()

    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--corpus-dir", default=str(DEFAULT_CORPUS_DIR))
    ap.add_argument("--base-model", choices=["ink2mini", "cpm5-15"], default="cpm5-15")
    ap.add_argument("--model-path", default="openbmb/MiniCPM5-15B-A2.5B")
    ap.add_argument("--slugs", default="all")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--min-steps", type=int, default=60)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--max-seq-len", type=int, default=4096)
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--use-dora", action="store_true", default=True)
    ap.add_argument("--no-dora", dest="use_dora", action="store_false")
    ap.add_argument("--no-4bit", action="store_true", default=False)
    ap.add_argument("--resume", action="store_true", default=False)
    ap.add_argument("--rescore-local", action="store_true", default=False)
    ap.add_argument("--scoreboard-only", action="store_true")
    ap.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=(
            "Deterministic seed for adapter init/dropout and stdlib RNG "
            "(default: 0). Ordering is sorted/corpus-order and generation "
            "is greedy, so the seed is the only randomness source."
        ),
    )
    args = ap.parse_args()

    try:
        validate_args(args)
    except (TypeError, ValueError) as exc:
        ap.error(_sanitize_message(str(exc)))

    # Normalize resolved paths back into args (no schema change) so every
    # downstream consumer uses the same script-anchored defaults, and
    # seed once at startup (GPU path re-seeds right before training).
    args.root = str(_resolve_root(getattr(args, "root", "")))
    args.corpus_dir = str(_resolve_corpus_dir(getattr(args, "corpus_dir", "")))
    try:
        apply_seed(args.seed)
    except ValueError as exc:
        ap.error(_sanitize_message(str(exc)))

    if not args.scoreboard_only:
        rc = train_and_eval_gpu(args)
        if rc != 0:
            return rc

    root = _resolve_root(getattr(args, "root", ""))
    if args.rescore_local:
        upd = rescore_saved_receipts(root)
        print(f"SIDORA_RESCORED_LOCAL updated={upd}", flush=True)

    matrix = load_ember_baseline_matrix(root)
    out = {
        "schema": "mogos.sidora-vs-incoda-scoreboard/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "total_packs": len(matrix),
        "matrix": matrix,
    }
    out_path = root / "sidora" / "SCOREBOARD-1V1.json"
    _write_json_sorted(out_path, out)
    print(f"SIDORA_SCOREBOARD_WRITTEN packs={len(matrix)} path={_display_token(str(out_path))}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
