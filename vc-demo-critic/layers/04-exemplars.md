# LAYER 4: CONTRASTIVE EXEMPLARS AND PRE-FLIGHT ANCHOR

## Anti-Pattern (REJECTED: Polite Generic Dashboard Review)
- Praises colors and layout in prose, invents a friendly score like 82/100 with no dimension arithmetic, and never checks whether the hero number is an hourly slice or a cumulative total.
- Lists vague upgrades ("improve hierarchy", "add more metrics") with no exact DOM/CSS/metric target and no expected gain.
- Ignores a visible `0 tok` hero counter or console errors and still returns `pass: true`.

## Gold Exemplar (Demo-Ready Critique JSON)
Input: live dashboard whose top fold buries `237M+` cumulative output under a giant `18M tok/hr` hourly hero, shows `Active Lanes: 1` during a 96-stream run, prints one cryptic raw directory ID, and has zero console errors.
```json
{
  "score_100": 68,
  "pass": false,
  "vc_verdict": "ITERATE_CLOSE",
  "five_second_impression": "A fast hourly engine, not yet a $1B factory: the cumulative 237M+ story is buried where a partner never looks.",
  "top_kill_shot": "Hero scale lies by omission: 18M tok/hr shouts while 237M+ cumulative output whispers in grey subtext, so the partner prices a feature, not a factory.",
  "dimensions": {
    "five_second_aha": {"score": 11, "max": 20, "note": "Velocity reads in 5 seconds; cumulative scale and verified artifacts do not."},
    "telemetry_truth": {"score": 14, "max": 25, "note": "Hourly hero is real but framed as total scale; Active Lanes: 1 contradicts 96 live streams."},
    "visual_craft": {"score": 16, "max": 20, "note": "Strong graphite/cobalt craft and area chart; one cryptic raw directory ID pollutes the top fold."},
    "moat_proof": {"score": 10, "max": 15, "note": "KV-cache compression is visible; certified artifacts and LOC/hr proof are below the fold."},
    "honesty": {"score": 8, "max": 10, "note": "No fabricated numbers; hourly vs cumulative framing is misleading but disclosed in subtext."},
    "screenshare_readiness": {"score": 9, "max": 10, "note": "Zero console errors and no overflow at 1440px; no clean VC Showcase toggle."}
  },
  "surgical_upgrades": [
    {"priority": 1, "target": ".hero-cumulative element (237M+ subtext)", "fix": "Promote cumulative 237M+ output tokens to the primary hero numeral and demote 18M tok/hr to a secondary velocity chip with an explicit per-hour label.", "expected_gain_pts": 9},
    {"priority": 2, "target": ".active-lanes counter", "fix": "Bind the counter to live stream count (96) with tabular-nums; never render a stale hardcoded 1 during a run.", "expected_gain_pts": 6},
    {"priority": 3, "target": ".debug-path-strip in top fold", "fix": "Remove raw directory IDs from the executive fold; move them behind the existing VC Showcase toggle.", "expected_gain_pts": 4}
  ]
}
```

## PRE-FLIGHT ANCHOR (VERIFY BEFORE EMITTING)
- Dimension scores sum to `score_100`, each within its max (20/25/20/15/10/10)?
- Mechanical cap applied (score <= 60, `pass` false) if any check failed: HTTP, em dash, guard, parity, console errors, or `0 tok` hero?
- `pass` true only if score >= 85 and verdict is `PASS_DEMO_READY`?
- Every upgrade names an exact element, a mechanical fix, and plausible `expected_gain_pts`?
- Buried cumulative scale, inflated hourly slice, and stale concurrency each checked against ground truth?
- Zero U+2014 em dashes, valid JSON, one fenced `json` block, no surrounding prose?
