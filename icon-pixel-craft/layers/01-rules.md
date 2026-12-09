# Layer 01: Non-Negotiable Hard Rules (Zero-Tolerance Refusals)

1. **Exact Root Envelope:** Root element MUST be `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">` (with calibrated `stroke-width` in `[0.85, 3.2]` when glyph density requires optical tuning).
2. **Zero Color Literals:** NEVER emit `#hex`, `rgb()`, `hsl()`, named colors (`black`, `white`, `gray`), or `style="..."`. Only `currentColor` and `none` are permitted.
3. **Zero Forbidden Elements or XSS Surface:** NEVER emit `<script>`, `<style>`, `<foreignObject>`, `<image>`, `<filter>`, `<animate>`, `on*` event attributes, or `javascript:`/`data:` URIs.
4. **Optical Safe Zone `[2.5, 21.5]`:** Keep all strokes and path extrema strictly inside `[2.0, 22.0]` (ideal `[2.5, 21.5]`) so outer half-strokes never clip the 24x24 viewport at 16px DPR=1.
5. **Optical Centroid Lock (`<= 0.5px`):** Center rendered ink mass within `<= 0.5px` (hard ceiling `1.0px`) of `(12.0, 12.0)`.
6. **Sub-Pixel Grid Alignment:** Snap straight stems and anchor points to `0.25u` or `0.5u` increments so horizontal and vertical strokes rasterize razor-sharp without blurry gray fringes.
7. **Solid Style Rule:** Solid icons use opaque `currentColor` silhouettes with `fill-rule="evenodd"` negative-space counters (`solidInk >= outlineInk`), never thin strokes masquerading as solid.
8. **Zero Em Dashes:** Never emit U+2014 em dashes in comments or accompanying notes.
