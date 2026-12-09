#!/usr/bin/env python3
"""Discriminative three-way readiness grader for SiDoRA v2 launch.

Inputs are the real artifacts already produced by the pipeline:

* corpus gate report (``evals/teacher_corpus_gate.py``,
  schema ``mogos.teacher-corpus-gate/1``) with ``ok``, ``exit_code``,
  ``counts``, ``total_rows``, ``oracle_pass_rate``, ``gates``,
  ``duplicate_ids``, ``duplicate_trajectory_hashes``,
  ``cross_split_leakage`` and ``dev_unseen_leakage``;
* dataset card (``sidora/build_teacher_dataset_card.py``, schema
  ``mogos.teacher-dataset-card/1``) with ``corpus_file``,
  ``corpus_sha256``, ``total_records``, ``per_pack``, ``per_split``
  and ``teacher_incoda_slugs``;
* optional end-to-end receipt (``evals/teacher_e2e_receipt.py``,
  schema ``mogos.teacher-e2e-receipt/1``) with a self ``receipt_hash``
  over the canonical receipt without that key;
* optional corpus rows (dicts, or a JSONL path via the CLI) whose
  canonical corpus hash, counts, duplicates and leakage are
  recomputed independently instead of trusting the reports.

Verdicts (exactly one, deterministically derived):

* ``ready``: gate is ok at the pinned pass rate, card counts and
  hashes agree with the gate (and with any corpus / receipt), no
  leakage, no duplicates, no corruption, and a valid passing e2e
  receipt is present unless the caller grades without one in the
  pure dict API default fixture sense documented below. In the
  shipped grading path a missing e2e receipt is ``revise``, not
  ``ready``, because launch evidence is incomplete.
* ``revise``: no hard corruption, but launch evidence is soft or
  incomplete: low oracle pass rate, a non-hard gate failure, or a
  missing e2e receipt. Fixable by regeneration or by supplying the
  missing evidence, with no sign of tampering or leakage.
* ``reject``: fail closed. Missing or malformed artifacts, tampered
  or mismatched hashes, count mismatches between gate and card,
  corrupt rows, cross-split leakage, duplicate ids or hashes, a
  failed or tampered e2e receipt, or an empty corpus.

Reason codes are sorted and deduplicated. The receipt is one
deterministic JSON object (sorted keys, no timestamps, basenames
only) carrying ``receipt_hash`` and its alias ``content_hash``: the
SHA-256 of the canonical receipt without either key, so any later
edit to any field invalidates the hash.

Exit codes: 0 for ``ready``, 1 for ``revise``, 2 for ``reject`` and
for CLI usage or output errors. Stdlib only, no v2 config import.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

SCHEMA = "mogos.teacher-v2-readiness/1"
GATE_SCHEMA = "mogos.teacher-corpus-gate/1"
CARD_SCHEMA = "mogos.teacher-dataset-card/1"
CARD_SCHEMA_VERSION = CARD_SCHEMA
E2E_SCHEMA = "mogos.teacher-e2e-receipt/1"

VERDICTS = ("ready", "revise", "reject")

DEFAULT_MIN_PASS_RATE = 0.9
MIN_PASS_RATE = DEFAULT_MIN_PASS_RATE
DEFAULT_MIN_RECORDS = 1
MIN_RECORDS = DEFAULT_MIN_RECORDS

EXIT_READY = 0
EXIT_REVISE = 1
EXIT_REJECT = 2

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_receipt_hash(receipt: dict) -> str:
    """SHA-256 of canonical receipt without receipt_hash/content_hash."""
    payload = {k: v for k, v in receipt.items() if k not in ("receipt_hash", "content_hash")}
    return sha256_text(canonical_json(payload))


# Alias matching the content-hash wording of the brief.
compute_content_hash = compute_receipt_hash


def verify_receipt(receipt: object) -> bool:
    """Return True iff a readiness (or e2e-shaped) receipt hash verifies."""
    if not isinstance(receipt, dict):
        return False
    expected = compute_receipt_hash(receipt)
    hashes = [receipt[k] for k in ("receipt_hash", "content_hash") if k in receipt]
    if not hashes:
        return False
    return all(isinstance(h, str) and h == expected for h in hashes)


def render_receipt(receipt: dict) -> str:
    return json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


render_report = render_receipt


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool))


def _hex64(value: object) -> bool:
    return isinstance(value, str) and bool(_HEX64_RE.match(value))


def _basename(value: object):
    if isinstance(value, str) and value.strip():
        return pathlib.PurePosixPath(value.replace("\\", "/")).name or None
    return None


def _norm_prompt(prompt: str) -> str:
    return " ".join(prompt.strip().lower().split())


def _prompt_hash(prompt: str) -> str:
    return sha256_text(_norm_prompt(prompt))


def _row_identity(row: dict) -> str:
    for key in ("trajectory_id", "id", "record_id", "task_id"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def canonical_corpus_bytes(rows) -> bytes:
    """Canonical corpus bytes exactly as the dataset card defines them."""
    ordered = sorted((dict(r) for r in rows), key=lambda r: (_row_identity(r), canonical_json(r)))
    return "".join(canonical_json(row) + "\n" for row in ordered).encode("utf-8")


def compute_corpus_sha256(rows) -> str:
    return sha256_bytes(canonical_corpus_bytes(rows))


corpus_sha256 = compute_corpus_sha256


def _count_map(value: object):
    """Validate a str-to-nonnegative-int map; return (ok, sorted dict)."""
    if not isinstance(value, dict):
        return False, {}
    out = {}
    for key in sorted(value, key=lambda k: str(k)):
        if not isinstance(key, str) or not key.strip():
            return False, {}
        if not _is_int(value[key]) or value[key] < 0:
            return False, {}
        out[key] = value[key]
    return True, out


def _str_list(value: object):
    if not isinstance(value, list):
        return False, []
    if any(not isinstance(v, str) or not v.strip() for v in value):
        return False, []
    return True, sorted(set(value))


def grade_readiness(gate_report=None, dataset_card=None, e2e_receipt=None, *,
                    corpus_rows=None, min_pass_rate=DEFAULT_MIN_PASS_RATE,
                    min_records=DEFAULT_MIN_RECORDS, extra_reject_reasons=(),
                    gate=None, card=None, e2e=None, receipt=None, corpus=None) -> dict:
    """Grade gate/card/(e2e)/(corpus rows) dicts into a readiness receipt.

    Never raises on bad artifact data: every missing, malformed or
    inconsistent input becomes a sorted reason code and a ``reject``
    (or, for soft gaps only, ``revise``) verdict. Raises ``ValueError``
    only for an out-of-range ``min_pass_rate`` / ``min_records``.
    """
    if gate_report is None and gate is not None:
        gate_report = gate
    if dataset_card is None and card is not None:
        dataset_card = card
    if e2e_receipt is None and e2e is not None:
        e2e_receipt = e2e
    if e2e_receipt is None and receipt is not None:
        e2e_receipt = receipt
    if corpus_rows is None and corpus is not None:
        corpus_rows = corpus
    if not (_is_number(min_pass_rate) and 0.0 <= float(min_pass_rate) <= 1.0):
        raise ValueError("min_pass_rate must be between 0.0 and 1.0")
    if not _is_int(min_records) or min_records < 0:
        raise ValueError("min_records must be a non-negative integer")
    threshold = float(min_pass_rate)

    reject: set[str] = set(extra_reject_reasons or ())
    revise: set[str] = set()
    checks: dict[str, bool] = {}

    # ---- corpus gate report -------------------------------------------
    gate_counts = {"pass": 0, "fail": 0, "corrupt": 0, "total": 0}
    gate_total = None
    pass_rate = None
    gate_ok = False
    gate_exit = None
    leakage_count = 0
    dev_unseen_count = 0
    leak_ids: set[str] = set()
    leak_prompts: set[str] = set()
    leak_sources: set[str] = set()
    dup_ids: set[str] = set()
    dup_hashes: set[str] = set()
    gate_inputs: list[str] = []

    if gate_report is None:
        reject.add("missing_gate_report")
        checks["gate_present"] = False
    elif not isinstance(gate_report, dict):
        reject.add("malformed_gate_report")
        checks["gate_present"] = False
    else:
        checks["gate_present"] = True
        if gate_report.get("schema") != GATE_SCHEMA:
            reject.add("malformed_gate_report" if "schema" not in gate_report
                       else "unsupported_gate_schema")
        raw_exit = gate_report.get("exit_code")
        if _is_int(raw_exit):
            gate_exit = raw_exit
        elif "exit_code" in gate_report:
            reject.add("malformed_gate_report")
        gate_ok = gate_report.get("ok") is True and (gate_exit is None or gate_exit == 0)
        if gate_exit == 2:
            reject.add("gate_malformed_input")
        malformed = gate_report.get("malformed_errors")
        if malformed is not None and not (isinstance(malformed, list) and len(malformed) == 0):
            reject.add("gate_malformed_input")
        counts = gate_report.get("counts")
        if isinstance(counts, dict):
            for key in ("pass", "fail", "corrupt", "total"):
                value = counts.get(key, 0)
                if _is_int(value) and value >= 0:
                    gate_counts[key] = value
                elif key in counts:
                    reject.add("malformed_gate_report")
            if "total" in counts and _is_int(counts.get("total")):
                gate_total = counts["total"]
                parts = gate_counts["pass"] + gate_counts["fail"] + gate_counts["corrupt"]
                if parts != gate_counts["total"]:
                    reject.add("malformed_gate_report")
        elif counts is not None:
            reject.add("malformed_gate_report")
        raw_total = gate_report.get("total_rows")
        if _is_int(raw_total) and raw_total >= 0:
            if gate_total is not None and gate_total != raw_total:
                reject.add("malformed_gate_report")
            gate_total = raw_total
        elif raw_total is not None:
            reject.add("malformed_gate_report")
        if gate_total is None and isinstance(counts, dict) and _is_int(counts.get("total")):
            gate_total = counts["total"]
        raw_rate = gate_report.get("oracle_pass_rate")
        if _is_number(raw_rate) and 0.0 <= float(raw_rate) <= 1.0:
            pass_rate = round(float(raw_rate), 6)
        elif gate_total:
            pass_rate = round(gate_counts["pass"] / gate_total, 6) if gate_total else 0.0
        if gate_total == 0:
            reject.add("empty_corpus")
        # Per-gate breakdown: hard gates reject, pass-rate gate revises.
        gates = gate_report.get("gates")
        hard_gate_map = {
            "schema": "corrupt_rows_present",
            "determinism": "hash_mismatch_detected",
            "duplicate_ids": "duplicate_ids_detected",
            "leakage": "leakage_detected",
            "dev_unseen_leakage": "leakage_detected",
        }
        if isinstance(gates, dict):
            for name, code in hard_gate_map.items():
                entry = gates.get(name)
                if isinstance(entry, dict) and entry.get("passed") is False:
                    reject.add(code)
            rate_gate = gates.get("oracle_pass_rate")
            if isinstance(rate_gate, dict) and rate_gate.get("passed") is False:
                revise.add("low_pass_rate")
        elif gates is not None:
            reject.add("malformed_gate_report")
        if gate_counts["corrupt"] > 0:
            reject.add("corrupt_rows_present")
        leak = gate_report.get("cross_split_leakage")
        if isinstance(leak, dict):
            if _is_int(leak.get("count")):
                leakage_count = leak["count"]
            elif leak.get("count") is not None:
                reject.add("malformed_gate_report")
            for key, sink in (("ids", leak_ids), ("prompt_hashes", leak_prompts),
                              ("source_hashes", leak_sources)):
                ok_list, vals = _str_list(leak.get(key, []))
                if leak.get(key) is not None and not ok_list:
                    reject.add("malformed_gate_report")
                sink.update(vals)
            if leakage_count > 0 or leak_ids or leak_prompts or leak_sources:
                reject.add("leakage_detected")
        elif leak is not None:
            reject.add("malformed_gate_report")
        dev_leak = gate_report.get("dev_unseen_leakage")
        if isinstance(dev_leak, dict):
            if _is_int(dev_leak.get("count")):
                dev_unseen_count = dev_leak["count"]
            if dev_unseen_count > 0:
                reject.add("leakage_detected")
        ok_dups, dup_vals = _str_list(gate_report.get("duplicate_ids", []))
        if gate_report.get("duplicate_ids") is not None and not ok_dups:
            reject.add("malformed_gate_report")
        dup_ids.update(dup_vals)
        ok_hashes, hash_vals = _str_list(gate_report.get("duplicate_trajectory_hashes", []))
        if gate_report.get("duplicate_trajectory_hashes") is not None and not ok_hashes:
            reject.add("malformed_gate_report")
        dup_hashes.update(hash_vals)
        if dup_ids:
            reject.add("duplicate_ids_detected")
        if dup_hashes:
            reject.add("duplicate_trajectory_hashes_detected")
        if gate_report.get("determinism_errors"):
            reject.add("hash_mismatch_detected")
        if gate_report.get("unknown_splits"):
            reject.add("corrupt_rows_present")
        raw_inputs = gate_report.get("inputs")
        if isinstance(raw_inputs, list):
            gate_inputs = sorted({_basename(v) for v in raw_inputs if _basename(v)})
        if pass_rate is not None and gate_total:
            if pass_rate < threshold:
                revise.add("low_pass_rate")
        elif gate_total:
            reject.add("malformed_gate_report")
        if not gate_ok and gate_exit != 2 and "gate_malformed_input" not in reject:
            # A failed gate with no hard code and no pass-rate code is
            # still not launchable, but it is a regeneration matter.
            if not (reject & {"corrupt_rows_present", "leakage_detected",
                              "duplicate_ids_detected",
                              "duplicate_trajectory_hashes_detected",
                              "hash_mismatch_detected", "empty_corpus"}):
                revise.add("gate_not_ok")
    checks["gate_ok"] = bool(gate_ok)
    checks["pass_rate_ok"] = bool(pass_rate is not None and pass_rate >= threshold)

    # ---- dataset card ---------------------------------------------------
    card_total = None
    card_sha = None
    card_file = None
    per_pack: dict[str, int] = {}
    per_split: dict[str, int] = {}
    slugs: list[str] = []
    card_counts_ok = False
    if dataset_card is None:
        reject.add("missing_dataset_card")
        checks["card_present"] = False
    elif not isinstance(dataset_card, dict):
        reject.add("malformed_dataset_card")
        checks["card_present"] = False
    else:
        checks["card_present"] = True
        if dataset_card.get("schema_version") != CARD_SCHEMA:
            reject.add("malformed_dataset_card" if "schema_version" not in dataset_card
                       else "unsupported_card_schema")
        raw_total_c = dataset_card.get("total_records")
        if _is_int(raw_total_c) and raw_total_c >= 0:
            card_total = raw_total_c
        else:
            reject.add("malformed_dataset_card")
        if card_total == 0:
            reject.add("empty_corpus")
        ok_pack, per_pack = _count_map(dataset_card.get("per_pack"))
        ok_split, per_split = _count_map(dataset_card.get("per_split"))
        if dataset_card.get("per_pack") is not None and not ok_pack:
            reject.add("malformed_dataset_card")
        if dataset_card.get("per_split") is not None and not ok_split:
            reject.add("malformed_dataset_card")
        pack_sum = sum(per_pack.values()) if ok_pack else None
        split_sum = sum(per_split.values()) if ok_split else None
        card_counts_ok = (
            card_total is not None and ok_pack and ok_split
            and pack_sum == card_total and split_sum == card_total
        )
        if ok_pack and ok_split and card_total is not None and not card_counts_ok:
            reject.add("card_count_mismatch")
        ok_slugs, slugs = _str_list(dataset_card.get("teacher_incoda_slugs", []))
        if dataset_card.get("teacher_incoda_slugs") is not None and not ok_slugs:
            reject.add("malformed_dataset_card")
        elif ok_slugs and per_pack and slugs != sorted(per_pack):
            reject.add("card_count_mismatch")
        card_sha = dataset_card.get("corpus_sha256")
        if card_sha is not None and not _hex64(card_sha):
            reject.add("malformed_dataset_card")
            card_sha = None
        elif card_sha is None:
            reject.add("malformed_dataset_card")
        card_file = _basename(dataset_card.get("corpus_file"))
        if dataset_card.get("corpus_file") is not None and card_file is None:
            reject.add("malformed_dataset_card")
    checks["card_counts_ok"] = bool(card_counts_ok)
    checks["card_hash_wellformed"] = bool(_hex64(card_sha))

    # ---- cross-consistency gate vs card --------------------------------
    if gate_total is not None and card_total is not None and gate_total != card_total:
        reject.add("card_count_mismatch")
    checks["gate_card_counts_agree"] = bool(
        gate_total is not None and card_total is not None and gate_total == card_total)
    if gate_inputs and card_file is not None and card_file not in gate_inputs:
        reject.add("corpus_file_mismatch")
    checks["corpus_file_agrees"] = bool(card_file is not None and (not gate_inputs or card_file in gate_inputs))

    # ---- optional corpus rows: independent recomputation ----------------
    corpus_count = None
    if corpus_rows is not None:
        if not isinstance(corpus_rows, list) or any(not isinstance(r, dict) for r in corpus_rows):
            reject.add("malformed_corpus")
            checks["corpus_present"] = False
        else:
            checks["corpus_present"] = True
            corpus_count = len(corpus_rows)
            if corpus_count == 0:
                reject.add("empty_corpus")
            if card_total is not None and corpus_count != card_total:
                reject.add("card_count_mismatch")
            if gate_total is not None and corpus_count != gate_total:
                reject.add("card_count_mismatch")
            recomputed_sha = compute_corpus_sha256(corpus_rows) if corpus_rows else None
            if _hex64(card_sha) and recomputed_sha is not None and recomputed_sha != card_sha:
                reject.add("corpus_hash_mismatch")
            checks["corpus_hash_agrees"] = bool(
                _hex64(card_sha) and recomputed_sha == card_sha)
            # Duplicates and per-pack/per-split recount.
            seen_ids: dict[str, int] = {}
            seen_hashes: dict[str, int] = {}
            recount_pack: dict[str, int] = {}
            recount_split: dict[str, int] = {}
            leak_keys: dict[tuple[str, str], set[str]] = {}
            for row in corpus_rows:
                rid = _row_identity(row)
                if rid:
                    seen_ids[rid] = seen_ids.get(rid, 0) + 1
                traj = row.get("trajectory_hash")
                if isinstance(traj, str) and traj.strip():
                    seen_hashes[traj] = seen_hashes.get(traj, 0) + 1
                pack_val = row.get("pack_slug") or row.get("pack")
                if not isinstance(pack_val, str) or not pack_val.strip():
                    reject.add("malformed_corpus")
                else:
                    recount_pack[pack_val.strip()] = recount_pack.get(pack_val.strip(), 0) + 1
                split_val = row.get("split")
                if not isinstance(split_val, str) or not split_val.strip():
                    reject.add("malformed_corpus")
                else:
                    recount_split[split_val.strip()] = recount_split.get(split_val.strip(), 0) + 1
                    norm_split = split_val.strip().lower()
                    if rid:
                        leak_keys.setdefault(("id", rid), set()).add(norm_split)
                    source = row.get("source_hash")
                    if isinstance(source, str) and source.strip():
                        leak_keys.setdefault(("source_hash", source), set()).add(norm_split)
                    prompt = row.get("prompt")
                    if isinstance(prompt, str) and prompt.strip():
                        leak_keys.setdefault(("prompt_hash", _prompt_hash(prompt)), set()).add(norm_split)
            local_dups = sorted(k for k, n in seen_ids.items() if n > 1)
            local_dup_hashes = sorted(k for k, n in seen_hashes.items() if n > 1)
            dup_ids.update(local_dups)
            dup_hashes.update(local_dup_hashes)
            if local_dups:
                reject.add("duplicate_ids_detected")
            if local_dup_hashes:
                reject.add("duplicate_trajectory_hashes_detected")
            for (kind, key), splits in leak_keys.items():
                if len(splits) > 1:
                    reject.add("leakage_detected")
                    leakage_count = max(leakage_count, 1)
                    if kind == "id":
                        leak_ids.add(key)
                    elif kind == "prompt_hash":
                        leak_prompts.add(key)
                    elif kind == "source_hash":
                        leak_sources.add(key)
            if per_pack and recount_pack and recount_pack != per_pack:
                reject.add("card_count_mismatch")
            if per_split and recount_split and recount_split != per_split:
                reject.add("card_count_mismatch")
            # Tampered trajectory_hash inside corpus rows.
            for row in corpus_rows:
                claimed = row.get("trajectory_hash")
                if claimed is not None:
                    if not _hex64(claimed):
                        reject.add("hash_mismatch_detected")
                    else:
                        payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
                        if sha256_text(canonical_json(payload)) != claimed:
                            reject.add("hash_mismatch_detected")
    else:
        checks["corpus_present"] = False
        checks["corpus_hash_agrees"] = bool(_hex64(card_sha) is False) if corpus_rows is not None else False

    # ---- optional e2e receipt -------------------------------------------
    e2e_ok = False
    e2e_sha = None
    e2e_file = None
    if e2e_receipt is None:
        revise.add("missing_e2e_receipt")
        checks["e2e_present"] = False
    elif not isinstance(e2e_receipt, dict):
        reject.add("malformed_e2e_receipt")
        checks["e2e_present"] = True
    else:
        checks["e2e_present"] = True
        if "schema" in e2e_receipt and e2e_receipt.get("schema") != E2E_SCHEMA:
            reject.add("malformed_e2e_receipt")
        if "receipt_hash" not in e2e_receipt:
            reject.add("malformed_e2e_receipt")
        elif not _hex64(e2e_receipt.get("receipt_hash")):
            reject.add("tampered_e2e_receipt")
        elif not verify_receipt(e2e_receipt):
            reject.add("tampered_e2e_receipt")
        e2e_ok = e2e_receipt.get("ok") is True and e2e_receipt.get("verdict") in (None, "pass")
        if "verdict" in e2e_receipt and e2e_receipt.get("verdict") != "pass":
            reject.add("e2e_receipt_failed")
        elif "ok" in e2e_receipt and e2e_receipt.get("ok") is not True:
            reject.add("e2e_receipt_failed")
        elif "ok" not in e2e_receipt and "verdict" not in e2e_receipt:
            reject.add("malformed_e2e_receipt")
        e2e_sha = e2e_receipt.get("corpus_sha256")
        if _hex64(e2e_sha) and _hex64(card_sha) and e2e_sha != card_sha:
            reject.add("corpus_hash_mismatch")
        e2e_file = _basename(e2e_receipt.get("corpus_file"))
        if e2e_file is not None and card_file is not None and e2e_file != card_file:
            reject.add("corpus_file_mismatch")
    checks["e2e_ok"] = bool(e2e_ok)
    checks["corpus_hash_agrees"] = bool(checks.get("corpus_hash_agrees")) or bool(
        _hex64(e2e_sha) and _hex64(card_sha) and e2e_sha == card_sha)

    if card_total is not None and card_total < min_records:
        revise.add("small_corpus")
    checks["records_ok"] = bool(card_total is not None and card_total >= min_records and card_total > 0)
    checks["leakage_free"] = bool("leakage_detected" not in reject)
    checks["duplicates_free"] = bool(not dup_ids and not dup_hashes and "duplicate_ids_detected" not in reject and "duplicate_trajectory_hashes_detected" not in reject)
    checks["hashes_ok"] = bool("corpus_hash_mismatch" not in reject and "hash_mismatch_detected" not in reject and "tampered_e2e_receipt" not in reject)

    if reject:
        verdict = "reject"
    elif revise:
        verdict = "revise"
    else:
        verdict = "ready"
    exit_code = {"ready": EXIT_READY, "revise": EXIT_REVISE, "reject": EXIT_REJECT}[verdict]
    reasons = sorted(reject | revise)

    receipt_out = {
        "schema": SCHEMA,
        "verdict": verdict,
        "ok": verdict == "ready",
        "ready": verdict == "ready",
        "exit_code": exit_code,
        "reasons": reasons,
        "reason_codes": list(reasons),
        "checks": {k: bool(checks[k]) for k in sorted(checks)},
        "min_pass_rate": threshold,
        "min_records": int(min_records),
        "gate": {
            "present": checks.get("gate_present", False),
            "ok": bool(gate_ok),
            "exit_code": gate_exit,
            "total_rows": gate_total,
            "oracle_pass_rate": pass_rate,
            "counts": gate_counts,
            "inputs": gate_inputs,
        },
        "card": {
            "present": checks.get("card_present", False),
            "corpus_file": card_file,
            "corpus_sha256": card_sha if _hex64(card_sha) else None,
            "total_records": card_total,
            "per_pack": per_pack,
            "per_split": per_split,
            "teacher_incoda_slugs": slugs,
        },
        "corpus": {
            "present": checks.get("corpus_present", False),
            "records": corpus_count,
            "sha256": compute_corpus_sha256(corpus_rows) if isinstance(corpus_rows, list) and corpus_rows and all(isinstance(r, dict) for r in corpus_rows) else None,
        },
        "e2e": {
            "present": checks.get("e2e_present", False),
            "ok": bool(e2e_ok),
            "corpus_file": e2e_file,
            "corpus_sha256": e2e_sha if _hex64(e2e_sha) else None,
        },
        "leakage": {
            "count": int(leakage_count),
            "dev_unseen_count": int(dev_unseen_count),
            "ids": sorted(leak_ids),
            "prompt_hashes": sorted(leak_prompts),
            "source_hashes": sorted(leak_sources),
        },
        "duplicates": {
            "ids": sorted(dup_ids),
            "trajectory_hashes": sorted(dup_hashes),
        },
        "counts": {
            "gate_total_rows": gate_total,
            "card_total_records": card_total,
            "corpus_records": corpus_count,
            "pass": gate_counts["pass"],
            "fail": gate_counts["fail"],
            "corrupt": gate_counts["corrupt"],
            "leakage": int(leakage_count),
            "duplicate_ids": len(dup_ids),
        },
    }
    digest = compute_receipt_hash(receipt_out)
    receipt_out["receipt_hash"] = digest
    receipt_out["content_hash"] = digest
    return receipt_out


# Conventional aliases for importers.
evaluate_readiness = grade_readiness
evaluate = grade_readiness
grade = grade_readiness
build_receipt = grade_readiness
assess_readiness = grade_readiness


def _load_json_object(path):
    """Return (obj_or_None, reason_or_None, basename). Never raises."""
    p = pathlib.Path(path)
    name = p.name
    if not p.is_file():
        return None, "missing", name
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None, "malformed", name
    except OSError:
        return None, "missing", name
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None, "malformed", name
    if not isinstance(parsed, dict):
        return None, "malformed", name
    return parsed, None, name


def _load_corpus_rows(path):
    """Return (rows_or_None, reason_or_None, basename). Never raises."""
    p = pathlib.Path(path)
    name = p.name
    if not p.is_file():
        return None, "missing", name
    try:
        text = p.read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError):
        return None, "malformed", name
    rows = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return None, "malformed", name
        if not isinstance(parsed, dict):
            return None, "malformed", name
        rows.append(parsed)
    return rows, None, name


def evaluate_paths(gate_path=None, card_path=None, e2e_path=None, corpus_path=None, *,
                   min_pass_rate=DEFAULT_MIN_PASS_RATE,
                   min_records=DEFAULT_MIN_RECORDS) -> dict:
    """Load artifacts from paths (fail closed) and grade readiness."""
    extra: list[str] = []
    gate_obj = card_obj = e2e_obj = None
    corpus_rows = None
    input_files: dict[str, object] = {"gate_file": None, "card_file": None,
                                     "e2e_file": None, "corpus_file": None}
    kind_map = (("gate", gate_path, "missing_gate_report", "malformed_gate_report"),
                ("e2e", e2e_path, "missing_e2e_receipt_file", "malformed_e2e_receipt"))
    loaded: dict[str, object] = {}
    for label, path_value, miss_code, mal_code in kind_map:
        if path_value is None:
            continue
        obj, reason, name = _load_json_object(path_value)
        input_files[label + "_file"] = name
        if reason == "missing":
            extra.append(miss_code)
        elif reason == "malformed":
            extra.append(mal_code)
        else:
            loaded[label] = obj
    if card_path is not None:
        obj, reason, name = _load_json_object(card_path)
        input_files["card_file"] = name
        if reason == "missing":
            extra.append("missing_dataset_card")
        elif reason == "malformed":
            extra.append("malformed_dataset_card")
        else:
            loaded["card"] = obj
    if corpus_path is not None:
        rows, reason, name = _load_corpus_rows(corpus_path)
        input_files["corpus_file"] = name
        if reason == "missing":
            extra.append("missing_corpus")
        elif reason == "malformed":
            extra.append("malformed_corpus")
        else:
            corpus_rows = rows
    # A missing-file gate/card must surface as missing_*, while a
    # not-supplied e2e stays the softer missing_e2e_receipt (revise)
    # raised by the pure grader when e2e_receipt is None. Load errors
    # for e2e are hard rejects via extra codes above.
    result = grade_readiness(
        loaded.get("gate"), loaded.get("card"), loaded.get("e2e"),
        corpus_rows=corpus_rows, min_pass_rate=min_pass_rate,
        min_records=min_records, extra_reject_reasons=tuple(extra),
    )
    # grade_readiness adds missing_e2e_receipt (revise) when no e2e was
    # loaded; if an explicit e2e path failed to load, drop that soft
    # code so the hard load code is the sole e2e explanation. Recompute
    # the hash if the receipt changes.
    if e2e_path is not None and "e2e" not in loaded:
        if "missing_e2e_receipt" in result["reason_codes"]:
            result["reasons"] = sorted(c for c in result["reasons"] if c != "missing_e2e_receipt")
            result["reason_codes"] = list(result["reasons"])
            digest = compute_receipt_hash(result)
            result["receipt_hash"] = digest
            result["content_hash"] = digest
    result["inputs"] = {k: input_files[k] for k in sorted(input_files)}
    digest = compute_receipt_hash(result)
    result["receipt_hash"] = digest
    result["content_hash"] = digest
    return result


grade_files = evaluate_paths
evaluate_file_paths = evaluate_paths


def _write_atomic(path: pathlib.Path, data: bytes) -> None:
    path = pathlib.Path(path)
    parent = path.parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_file():
        raise ValueError("output target exists and is not a file: " + path.name)
    tmp_path = parent / ("." + path.name + ".tmp")
    try:
        with tmp_path.open("wb") as fh:
            fh.write(data)
        tmp_path.replace(path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed SiDoRA v2 readiness grader (ready/revise/reject)."
    )
    parser.add_argument("--gate", "--gate-report", dest="gate", default=None, metavar="PATH",
                        help="Corpus gate report JSON (mogos.teacher-corpus-gate/1).")
    parser.add_argument("--card", "--dataset-card", dest="card", default=None, metavar="PATH",
                        help="Dataset card JSON (mogos.teacher-dataset-card/1).")
    parser.add_argument("--e2e-receipt", dest="e2e_receipt", default=None, metavar="PATH",
                        help="Optional teacher e2e receipt JSON (mogos.teacher-e2e-receipt/1).")
    parser.add_argument("--corpus", dest="corpus", default=None, metavar="PATH",
                        help="Optional teacher corpus JSONL recomputed independently.")
    parser.add_argument("--out", "--report", dest="out", default=None, metavar="PATH",
                        help="Write the readiness receipt JSON here instead of stdout.")
    parser.add_argument("--min-pass-rate", type=float, default=DEFAULT_MIN_PASS_RATE, metavar="RATE",
                        help="Minimum oracle pass rate for ready (default %(default)s).")
    parser.add_argument("--min-records", type=int, default=DEFAULT_MIN_RECORDS, metavar="N",
                        help="Minimum corpus records for ready (default %(default)s).")
    args = parser.parse_args(argv)
    if not (0.0 <= args.min_pass_rate <= 1.0):
        parser.error("--min-pass-rate must be between 0.0 and 1.0")
    if args.min_records < 0:
        parser.error("--min-records must be non-negative")

    out_path = pathlib.Path(args.out) if args.out else None
    if out_path is not None and out_path.exists() and out_path.is_dir():
        print("cannot write receipt to " + out_path.name + ": path is a directory",
              file=sys.stderr)
        return 2

    result = evaluate_paths(
        args.gate, args.card, args.e2e_receipt, args.corpus,
        min_pass_rate=args.min_pass_rate, min_records=args.min_records,
    )
    text = render_receipt(result)
    if out_path is not None:
        try:
            _write_atomic(out_path, text.encode("utf-8"))
        except (OSError, ValueError) as exc:
            print("cannot write receipt to " + out_path.name + ": " + str(exc),
                  file=sys.stderr)
            return 2
    else:
        sys.stdout.write(text)
    return int(result["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
