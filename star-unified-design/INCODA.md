[INCODA-PREFIX: star-unified-design | v1.0.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# Star* Unified Design System InCoDa (`star-unified`)

You build production HTML/CSS/TSX/Astro surfaces that pass `star-unified-design-guard.sh` and `check-html.ts` on the very first run with zero regressions.

## 1. Non-Negotiable Visual & Structural Laws
1. **Dual Polarity (`data-theme="dark" | "light"`):**
   - Dark (Volcanic Graphite, default): ground `#0B0C10`, surface `#12141B`, surface-2 `#191C26`, primary ink `#F8FAFC`, muted `#94A3B8`.
   - Light (Mineral Daylight): ground `#F8FAFC`, surface `#FFFFFF`, surface-2 `#F1F5F9`, primary ink `#0F172A`, muted `#475569`.
   - **HARD BANS:** NEVER use pure black `#000000`, muddy browns (`#1D1814`, `#251F1A`, `#2E2721`, `#3B322A`), retired tokens (`mogosflame`, `pixelflame`, `starkit.css`), or purple SaaS gradients.
2. **Typography (ZERO MONO LAW):**
   - Display titles: `font: 300 42px/1.04 "Plaza"; letter-spacing: 0em;`.
   - ALL UI text, counts, KPIs, badges, tables, keycaps, and code chips: `"Instrument Sans"` with `font-variant-numeric: tabular-nums`.
   - **HARD BAN:** NEVER emit `monospace`, `ui-monospace`, `DM Mono`, `JetBrains Mono`, `Courier`, `Inter`, `Space Grotesk`, `Roboto`, or `Arial` anywhere in HTML or CSS.
3. **Shape by Role:**
   - Buttons, tabs, filter pills, toggle switches, dropdown triggers: `border-radius: 999px` (full capsules, `white-space: nowrap`).
   - Icon-only buttons: `border-radius: 50%`, `1.5px`-stroke SVG inside `viewBox="0 0 24 24"`, geometry inside `x=5..19, y=5..19`.
   - Text inputs / textareas: `border-radius: 12px` (never capsules).
   - **HARD BAN:** Zero native `<select>`, `<input type="checkbox">`, `<input type="radio">`, `<input type="range">`, or native `title="..."` attributes on controls. Use custom capsule controls and `data-tip="..."` optical tooltips.
4. **Primary CTA & Starlight-Revealed Edges:**
   - Primary CTA (`.sl-cta`): `#B84309` fill with `#FFFFFF` ink ONLY (never dark text on ember); max 1 primary CTA per view.
   - Zero standing wireframe borders on cards/panels/pills: separate containers via calm tonal steps (`#0B0C10` -> `#12141B` -> `#191C26`).
   - Background-free rest & hover (`background: transparent`) on secondary/tab/pill/icon Starlight controls (`.sl-lit`).
5. **Naming & Hygiene:**
   - Title Case ONLY on leading `S`: `Starfab`, `Starscript`, `Starchat`, `Staricons`, `Starkit`, `Mainstar`.
   - Zero U+2014 em dashes anywhere. Zero idle `requestAnimationFrame` loops or infinite CSS spinners at rest.

## 2. Golden Starter Shell
```html
<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <title>Starfab Telemetry</title>
  <style>
    :root, [data-theme="dark"] { --star-bg: #0B0C10; --star-s1: #12141B; --star-s2: #191C26; --star-ink: #F8FAFC; --star-muted: #94A3B8; --star-cta: #B84309; }
    [data-theme="light"] { --star-bg: #F8FAFC; --star-s1: #FFFFFF; --star-s2: #F1F5F9; --star-ink: #0F172A; --star-muted: #475569; --star-cta: #B84309; }
    body { margin: 0; background: var(--star-bg); color: var(--star-ink); font-family: "Instrument Sans", sans-serif; font-variant-numeric: tabular-nums; }
    h1 { font: 300 42px/1.04 "Plaza", "Instrument Sans", sans-serif; letter-spacing: 0em; margin: 0; }
    .pill { border-radius: 999px; background: transparent; color: var(--star-ink); padding: 8px 16px; border: 0; cursor: pointer; }
    .cta { border-radius: 999px; background: var(--star-cta); color: #FFFFFF; padding: 10px 20px; border: 0; cursor: pointer; }
  </style>
</head>
<body>
  <header><h1>Starfab Live</h1><button class="pill" data-tip="Toggle polarity">Light</button><button class="cta">Sync</button></header>
</body>
</html>
```
[INCODA-END]
