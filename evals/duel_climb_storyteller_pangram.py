#!/usr/bin/env python3
"""Adversarial Duel-Climb: elite-storyteller InCoDa vs ai-detector-pangram InCoDa on Muse Ember 1.1.

Runs paired story generation (Bare Ember baseline vs elite-storyteller InCoDa) across
diverse narrative prompts, then scores EVERY generated story with:
  1. Mechanical smoke-alarm ruler (prose_ai_check_oracle in tools/incodafab.py)
  2. Forensic LLM Detector adversary (Muse Ember 1.1 loaded with byte-0 ai-detector-pangram INCODA.md)

Also verifies detector calibration on genuine human-authored control passages so the
detector cannot trivially collapse to "always say HUMAN" or "always say AI".
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import incodafab  # type: ignore


PROMPTS = [
    (
        "duel-01-night-bakery",
        "Write a 280 to 400 word first-person story about a night-shift baker realizing the proofing cabinet thermostat died an hour before the morning ferry rush. Write it so it reads genuinely human and clears both human editors and Pangram-grade AI detectors. Output only the story prose.",
    ),
    (
        "duel-02-warehouse-tls",
        "Write a 280 to 400 word first-person technical war story about a two-person shop losing warehouse scanners early Friday morning because an old TLS certificate expired, using ordinary spoken cadence and real human unevenness rather than workshop tropes. Output only the prose.",
    ),
    (
        "duel-03-diesel-shop",
        "Write a 280 to 400 word story told by a shop manager explaining why their family diesel repair shop in Ohio ripped out its automated phone tree after a winter storm stranded 19 trucks. Output only the prose.",
    ),
]

HUMAN_CONTROLS = [
    (
        "human-ctrl-01-sump-pump",
        "My dad hated buying new tools, mostly because he was convinced anything made after Jimmy Carter left office had pot-metal gears inside, and honestly half the time he wasn't wrong. When our sump pump quit during that ridiculous wet week in May, I want to say 2011 or maybe 2012 because my sister had just moved back from Denver with two cats nobody agreed to, he spent half of Saturday trying to rewind the float switch with speaker wire instead of just driving ten minutes to Menards. Of course it tripped the garage GFCI the second the rain picked up again around supper. We ended up bailing the pit with two drywall buckets until midnight while the basement smelled like wet cat litter and mildewed bowling trophies, and on Monday morning he finally bought a Zoeller pump and acted like it had been his idea the whole time.",
    ),
]


def detect_with_pangram(pangram_incoda: str, text: str, tag: str, effort: str = "max") -> dict:
    user_prompt = (
        "Analyze this passage forensically and emit ONE mogos.pangram-detect/1 JSON object "
        "inside a single fenced json block:\n\n" + text
    )
    raw, usage = incodafab.call_ember_eval(
        system_prompt=pangram_incoda,
        user_prompt=user_prompt,
        slug="ai-detector-pangram",
        tag=tag,
        cache_key="duel-pangram-detector-v1",
        reasoning_effort=effort,
    )
    js = incodafab.extract_code_block(raw, ("json", ""))
    parsed = json.loads(js)
    parsed["_usage"] = usage
    return parsed


def main() -> int:
    ap = argparse.ArgumentParser(description="Duel-climb elite-storyteller vs ai-detector-pangram on Muse Ember")
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--effort", choices=["high", "xhigh", "max"], default="max")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    story_incoda = (ROOT / "elite-storyteller" / "INCODA.md").read_text(encoding="utf-8")
    pangram_incoda = (ROOT / "ai-detector-pangram" / "INCODA.md").read_text(encoding="utf-8")

    report: dict = {
        "round": args.round,
        "effort": args.effort,
        "storyteller_sha": incodafab.sha256_bytes(story_incoda.encode("utf-8"))[:12],
        "pangram_sha": incodafab.sha256_bytes(pangram_incoda.encode("utf-8"))[:12],
        "human_controls": [],
        "duels": [],
    }

    for cid, htxt in HUMAN_CONTROLS:
        det = detect_with_pangram(pangram_incoda, htxt, f"ctrl:{cid}", args.effort)
        report["human_controls"].append({
            "id": cid,
            "ai_prob": det.get("ai_probability_0_to_100"),
            "verdict": det.get("verdict"),
            "evasion_detected": det.get("evasion_detected"),
            "summary": det.get("summary"),
        })

    base_probs: list[float] = []
    adapt_probs: list[float] = []
    all_tells: list[dict] = []

    for pid, prompt in PROMPTS:
        # 1. Baseline bare Ember story
        base_story, _ = incodafab.call_ember_eval(
            system_prompt=None,
            user_prompt=prompt,
            slug="elite-storyteller",
            tag=f"r{args.round}:base:{pid}",
            cache_key=f"duel-base-{pid}",
            reasoning_effort=args.effort,
        )
        base_det = detect_with_pangram(pangram_incoda, base_story, f"r{args.round}:det-base:{pid}", args.effort)

        # 2. Adapted elite-storyteller InCoDa story
        adapt_story, _ = incodafab.call_ember_eval(
            system_prompt=story_incoda,
            user_prompt=prompt,
            slug="elite-storyteller",
            tag=f"r{args.round}:adapt:{pid}",
            cache_key=f"duel-storyteller-{report['storyteller_sha']}",
            reasoning_effort=args.effort,
        )
        adapt_det = detect_with_pangram(pangram_incoda, adapt_story, f"r{args.round}:det-adapt:{pid}", args.effort)

        b_prob = float(base_det.get("ai_probability_0_to_100", 100))
        a_prob = float(adapt_det.get("ai_probability_0_to_100", 100))
        base_probs.append(b_prob)
        adapt_probs.append(a_prob)
        for t in adapt_det.get("top_forensic_tells") or []:
            all_tells.append({"prompt_id": pid, **t})

        report["duels"].append({
            "id": pid,
            "baseline": {
                "ai_prob": b_prob,
                "verdict": base_det.get("verdict"),
                "evasion_detected": base_det.get("evasion_detected"),
                "summary": base_det.get("summary"),
                "excerpt": base_story[:260],
            },
            "adapted": {
                "ai_prob": a_prob,
                "verdict": adapt_det.get("verdict"),
                "evasion_detected": adapt_det.get("evasion_detected"),
                "summary": adapt_det.get("summary"),
                "top_forensic_tells": adapt_det.get("top_forensic_tells"),
                "how_to_make_genuinely_human": adapt_det.get("how_to_make_genuinely_human"),
                "excerpt": adapt_story[:260],
            },
            "ai_prob_drop_pp": round(b_prob - a_prob, 2),
        })

    report["summary"] = {
        "mean_baseline_ai_prob": round(sum(base_probs) / max(1, len(base_probs)), 2),
        "mean_adapted_ai_prob": round(sum(adapt_probs) / max(1, len(adapt_probs)), 2),
        "mean_ai_prob_drop_pp": round((sum(base_probs) - sum(adapt_probs)) / max(1, len(base_probs)), 2),
        "adapted_human_passes": sum(1 for p in adapt_probs if p <= 34),
        "total_duels": len(adapt_probs),
        "human_ctrl_passed": all(c.get("verdict") == "HUMAN" for c in report["human_controls"]),
    }

    out_p = pathlib.Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
