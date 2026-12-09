# Layer 04: Contrastive Exemplars (Opus Starline Master vs Rejected Slop)

## Exemplar 1: `shield-check` (OPUS_PARITY >= 96/100)
```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
  <path d="M12 3L4.5 6.25V11.5C4.5 16.25 7.75 19.75 12 21C16.25 19.75 19.5 16.25 19.5 11.5V6.25L12 3Z"/>
  <path d="M8.75 12.25L11 14.5L15.5 9.75"/>
</svg>
```
Why it wins: bbox `[4.5, 3.0, 19.5, 21.0]`, centroid `(12.0, 11.9)`, 100% 0.25u snapped, 16px ink density ~19%, zero color literals.

## Exemplar 2: `server-cluster` (Dense Glyph Optical Calibration: stroke-width="1.25")
```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3.5" y="3.5" width="17" height="7" rx="2"/>
  <rect x="3.5" y="13.5" width="17" height="7" rx="2"/>
  <line x1="7" y1="7" x2="7.5" y2="7"/>
  <line x1="7" y1="17" x2="7.5" y2="17"/>
  <line x1="11" y1="7" x2="17" y2="7"/>
  <line x1="11" y1="17" x2="17" y2="17"/>
</svg>
```
Why it wins: thinner `1.25u` stroke prevents 16px vertical blur between stacked trays while keeping centroid at `(12.0, 12.0)`.

## Counter-Exemplar (REJECTED 0/100)
```xml
<svg viewBox="0 0 32 32" stroke="#333333" style="fill:none">
  <path d="M0.13 0.27 L31.9 31.8"/>
</svg>
```
Why rejected: wrong viewBox (`32x32`), hardcoded `#333333`, inline `style=`, clips margins, off-grid coordinates.

## Pre-Flight Anchor
Before emitting `<svg>`, mentally verify: `viewBox="0 0 24 24"`? `currentColor` only? bbox inside `[2.5, 21.5]`? centroid near `(12, 12)`? all anchors on `0.25u` grid? stroke calibrated for density? Emit ONLY clean `<svg>...</svg>`.
