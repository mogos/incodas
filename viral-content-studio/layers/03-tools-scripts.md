# Layer 3: Exact Commands, Grading Gates and Templates (Viral Content Studio)

## Grade one package before shipping (mechanical self-check)
```bash
python3 -c "import json,sys; d=json.load(open('package.json')); print(d['verdict'], d['score_100'])"
```
A package with verdict `REJECT`, any dimension below 4, or any persona verdict `bounce` does not ship. Fix the named friction point and regrade; never ship on a first-pass feeling.

## Required JSON schema (viral-content-package/1)
Emit one JSON object with exactly these top-level keys:
- `schema`: the literal string `"viral-content-package/1"`.
- `product_truth`: one sentence, what the product measurably does today.
- `primary_audience`: role plus situation for the single cold audience.
- `audience_rejected`: the runner-up audience and why it was not picked.
- `hooks`: list of three hook strings (number-led, moment-led, contrast-led).
- `proof_anchors`: list of objects with keys `claim`, `status` (`OBSERVED` or `PROOF_GAP`), `evidence`.
- `video_script`: list of objects with keys `beat`, `line`, `on_screen`.
- `caption`: the caption copy as one string.
- `visual_system`: the literal system name (`"Volcanic Graphite"` or `"Mineral Daylight"`).
- `visual_direction`: object with keys `palette`, `framing`, `light`, `first_fixation`.
- `cta`: the single verb-first call to action.
- `wincer_dimensions`: object with the six dimension keys, each an object with `score` (0 to 10) and `evidence`.
- `personas`: list of three objects with keys `persona`, `verdict` (`stop`, `skeptical`, `act`, or `bounce`), `first_friction`, `fix`.
- `score_100`: package score, mean of the six dimensions times 10, after caps.
- `verdict`: exactly one of `SHIP`, `REWORK`, `REJECT`.
- `test_plan`: object with keys `platform`, `primary_metric`, `kill_rule`, `run_window`.

## Cap rules (apply in this order)
1. Any `PROOF_GAP` claim written as measured fact, any banned phrase, or a missing `cta`: cap `score_100` at 45, verdict `REJECT`.
2. Any dimension below 4 or any persona `bounce` without a recorded fix: cap at 64, verdict `REWORK`.
3. Otherwise verdict `SHIP` when `score_100` is 65 or above.

## Gate honesty
Grading is a self-check rubric, not a measurement. The `test_plan.kill_rule` is the real gate: name the metric and threshold before launch (for example "stop if 3-second hold rate is under 30 percent after 2000 impressions"). Never report a rubric score as audience evidence.
