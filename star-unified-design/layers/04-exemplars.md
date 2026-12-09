## Layer 4: Golden Exemplars

### Exemplar 1: Golden Starter Shell (canonical starting point)
```html
<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Starfab Telemetry</title>
  <style>
    :root, [data-theme="dark"] { --star-bg: #0B0C10; --star-s1: #12141B; --star-s2: #191C26; --star-ink: #F8FAFC; --star-muted: #94A3B8; --star-cta: #B84309; --star-danger: #DC2626; }
    [data-theme="light"] { --star-bg: #F8FAFC; --star-s1: #FFFFFF; --star-s2: #F1F5F9; --star-ink: #0F172A; --star-muted: #475569; --star-cta: #B84309; --star-danger: #DC2626; }
    body { margin: 0; background: var(--star-bg); color: var(--star-ink); font-family: "Instrument Sans", sans-serif; font-variant-numeric: tabular-nums; }
    h1 { font: 300 42px/1.04 "Plaza", "Instrument Sans", sans-serif; letter-spacing: 0em; margin: 0; }
    header { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 16px 20px; }
    .pill { border-radius: 999px; background: transparent; color: var(--star-ink); padding: 10px 18px; min-height: 44px; border: 0; cursor: pointer; white-space: nowrap; }
    .cta { border-radius: 999px; background: var(--star-cta); color: #FFFFFF; padding: 10px 20px; min-height: 44px; border: 0; cursor: pointer; white-space: nowrap; }
    .pill:focus-visible, .cta:focus-visible, input:focus-visible { outline: 2px solid var(--star-ink); outline-offset: 2px; }
    label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
    input { border-radius: 12px; background: var(--star-s2); color: var(--star-ink); border: 0; padding: 10px 14px; min-height: 44px; }
    .scroll-region { overflow-x: auto; }
    @media (max-width: 719px) { header { flex-direction: column; align-items: stretch; } }
    @media (prefers-reduced-motion: reduce) { * { transition: none; } }
  </style>
</head>
<body>
  <header><h1>Starfab Live</h1><button class="pill" data-tip="Toggle polarity" aria-pressed="false">Light</button><button class="cta">Sync</button></header>
  <main><label for="q">Search lanes</label><input id="q" type="text" placeholder="Search lanes" /></main>
</body>
</html>
```
Notice: both polarity scopes defined up front (including `--star-danger`), viewport meta present, Plaza display rule exact, Instrument Sans tabular body text, capsule `999px` controls with `data-tip` (no native `title`) and 44px minimum hit areas, a `:focus-visible` ring on every control, a real `<label>` for the `12px` input, single `#B84309` CTA with `#FFFFFF` ink, header stacking below 720px, tables confined to `.scroll-region`, reduced motion honored, zero standing borders.

### Exemplar 2 (WRONG -> RIGHT): Native dropdown vs custom capsule pills
**WRONG:** a native dropdown or radio group for tier filtering, rectangular buttons, and a hand-drawn outline around each control.
**RIGHT:** a `role="tablist"` row of background-free `.sl-lit` capsules (`border-radius: 999px; white-space: nowrap`) with `aria-selected`, ArrowLeft / ArrowRight / Escape handling, and `data-tip` tooltips; the active pill steps to `--star-s2` instead of gaining a border.

### Exemplar 3 (WRONG -> RIGHT): Wireframe cards vs tonal steps
**WRONG:** pure black ground, cards outlined in a light stroke, muted brown surfaces, and dark text on the ember CTA fill.
**RIGHT:** Volcanic Graphite ground `#0B0C10`, panels stepping through `#12141B` then `#191C26` with no stroke, primary ink `#F8FAFC`, muted `#94A3B8`, and the single `.sl-cta` in `#B84309` with `#FFFFFF` ink.

### Exemplar 4 (WRONG -> RIGHT): KPI strip and table voice
**WRONG:** counts and code-like labels set in a monospace face so columns "look technical", with values that jitter as digits change width.
**RIGHT:** every number, label, badge, and table cell in Instrument Sans with `font-variant-numeric: tabular-nums`; labels in muted ink, values in primary ink, alignment stable in both polarities.

---

## Pre-Flight Anchor (Verify Before Returning)
- [ ] `data-theme="dark"` on `<html>` plus a working Dark (`#0B0C10`) / Light (`#F8FAFC`) toggle with complete token scopes
- [ ] Plaza display title exact; Instrument Sans tabular-nums everywhere; ZERO monospace faces, `#000000`, muddy browns, retired tokens, purple gradients
- [ ] Shape by role: `999px` capsules, icon buttons `50%`, inputs `12px`; zero native select / checkbox / radio / range / `title=`
- [ ] Exactly one `#B84309` `#FFFFFF`-ink primary CTA per view; secondary controls background-transparent
- [ ] Containers separated by tonal steps, zero standing wireframe borders; accessible labels, focus-visible rings, keyboard handling, reduced motion honored
- [ ] Viewport meta present; below 720px stacks to one column, 720px to 1100px two columns, region-only table scroll, every control hit area at least 44px; no `outline: none` without an equal `:focus-visible` replacement
- [ ] Zero U+2014 em dashes; guard (`star-unified-design-guard.sh`) and `check-html.ts` clean
