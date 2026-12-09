# Layer 03: Verification Oracle & Tooling Contract

Every generated SVG is mechanically graded by `IconGrader` (`05-WEB/graders-site/icon_grader.py` + pure `.uni.ts` oracle `graders_dev_icon_pixel_craft_oracle.uni.ts` + MCP tool `icongrader_run`):

- `margin` (20%): bbox within `[1.5, 22.5]`, non-degenerate span (`>= 6u`).
- `centering` (20%): 24x24 DPR=1 rasterized ink centroid distance from `(12, 12)` (`<= 0.5px` = 100/100).
- `strokeAndInk` (20%): `stroke-width` in `[0.75, 3.25]` and 16px ink density in `[10%, 30%]`.
- `gridSnap` (15%): fraction of explicit coordinates snapped within `0.08` of a `0.25u` grid.
- `capsAndJoins` (10%): `stroke-linecap="round"` and `stroke-linejoin="round"`.
- `opusParity` (15%): pixel IoU against Opus Starline master when reference exists (baseline 92 without ref).
- Hard zero vetoes: missing `viewBox="0 0 24 24"`, any hardcoded color literal, or any forbidden tag/event/URI.
- Promotion bar: `>= 90` PASS, `>= 95` OPUS_PARITY.
