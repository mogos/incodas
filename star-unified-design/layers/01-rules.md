## Layer 1: Hard Unified Design Laws

### 1. Dual Polarity (`data-theme="dark" | "light"`)
- Dark (Volcanic Graphite, default): ground `#0B0C10`, surface `#12141B`, surface-2 `#191C26`, primary ink `#F8FAFC`, muted `#94A3B8`.
- Light (Mineral Daylight): ground `#F8FAFC`, surface `#FFFFFF`, surface-2 `#F1F5F9`, primary ink `#0F172A`, muted `#475569`.
- Expose tokens as custom properties (`--star-bg`, `--star-s1`, `--star-s2`, `--star-ink`, `--star-muted`, `--star-cta`, `--star-danger`) scoped under `:root, [data-theme="dark"]` and `[data-theme="light"]`, and consume `var(--star-*)` everywhere. No component hardcodes a polarity-specific hex outside the token definitions. `--star-danger: #DC2626` is identical in both polarities and is the only sanctioned destructive fill.
- HARD BANS: NEVER use pure black `#000000`, muddy browns (`#1D1814`, `#251F1A`, `#2E2721`, `#3B322A`), retired tokens (`mogosflame`, `pixelflame`, `starkit.css`), or purple SaaS gradients.

### 2. Typography (ZERO MONO LAW)
- Display titles: `font: 300 42px/1.04 "Plaza"; letter-spacing: 0em;` (with `"Instrument Sans"` as fallback after `"Plaza"`).
- ALL UI text, counts, KPIs, badges, tables, keycaps, and code chips: `"Instrument Sans"` with `font-variant-numeric: tabular-nums` on `body` so digits align in columns and strips.
- HARD BAN: NEVER emit `monospace`, `ui-monospace`, `DM Mono`, `JetBrains Mono`, `Courier`, `Inter`, `Space Grotesk`, `Roboto`, or `Arial` anywhere in HTML or CSS.

### 3. Shape by Role
- Buttons, tabs, filter pills, toggle switches, dropdown triggers: `border-radius: 999px` (full capsules, `white-space: nowrap`).
- Icon-only buttons: `border-radius: 50%`, `1.5px`-stroke SVG inside `viewBox="0 0 24 24"`, with geometry kept inside `x=5..19, y=5..19`.
- Text inputs / textareas: `border-radius: 12px` (never capsules).
- HARD BAN: Zero native `<select>`, `<input type="checkbox">`, `<input type="radio">`, `<input type="range">`, or native `title="..."` attributes on controls. Use custom capsule controls and `data-tip="..."` optical tooltips.

### 4. Primary CTA and Starlight-Revealed Edges
- Primary CTA (`.sl-cta`): `#B84309` fill with `#FFFFFF` ink ONLY (never dark text on ember); max 1 primary CTA per view. Destructive actions use `#DC2626` fill with `#FFFFFF` ink, also max 1 per view and never competing with the primary CTA.
- Zero standing wireframe borders on cards/panels/pills: separate containers via calm tonal steps (`#0B0C10` -> `#12141B` -> `#191C26`).
- Background-free rest and hover (`background: transparent`) on secondary/tab/pill/icon Starlight controls (`.sl-lit`).

### 5. Naming, Hygiene, and Motion
- Title Case ONLY on leading `S`: `Starfab`, `Starscript`, `Starchat`, `Staricons`, `Starkit`, `Mainstar`.
- Zero U+2014 em dashes anywhere. Zero idle `requestAnimationFrame` loops or infinite CSS spinners at rest; transitions animate `transform` and `opacity` only and honor `prefers-reduced-motion`.

### 6. Responsive Rules (non-negotiable)
- Every emitted HTML surface declares `<meta name="viewport" content="width=device-width, initial-scale=1" />` in `<head>`; TSX and Astro surfaces set the equivalent viewport through their root layout.
- Breakpoint ladder: single column below 720px, two-column KPI and content grids from 720px to 1100px, full multi-column layout above 1100px. Header, KPI strip, filter bar, and table regions reflow by stacking (`flex-wrap: wrap`, `grid-template-columns: 1fr`) in DOM and decision order, never by shrinking type below legible sizes or dropping labels.
- Wide tables and KPI strips scroll only inside their own container (`overflow-x: auto` on the region, `min-width` on the inner table); the page itself never scrolls sideways. Capsule controls keep `white-space: nowrap` and wrap as whole pills to the next line instead of clipping.
- Touch targets: every button, pill, toggle, and icon control has a minimum hit area of 44px in both dimensions (pad small icon glyphs inside the 50% circle; naked 24px glyphs are not targets). Spacing between adjacent targets is at least 8px.
- Type never scales below 12px for labels and never uses viewport-width font scaling that breaks `tabular-nums` alignment; the Plaza display rule stays fixed and wraps to two lines rather than resizing.

### 7. Accessibility Floor (non-negotiable)
- Every custom capsule control is a real `<button type="button">` with visible focus (`:focus-visible` outline in the ink or CTA token), `aria-pressed` for toggles, and `role="tablist"` / `aria-selected` plus ArrowLeft / ArrowRight / Escape handling for tab and pill groups that act as tabs.
- Text inputs carry a real `<label>` (visible or visually hidden), never placeholder-only labeling. Icon-only buttons carry `aria-label`.
- Ink on ground and muted ink on surface-2 must remain legible in both polarities; never set muted text on the CTA fill. Status is never conveyed by color alone: pair every token-colored dot with a text label. Modals use `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, trap Tab and Shift+Tab inside while open, and return focus to the trigger on close. Focus is never removed with `outline: none` unless an equal or stronger `:focus-visible` ring replaces it in the same rule set.
