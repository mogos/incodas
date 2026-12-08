## Layer 3: Minimalist Web Skeleton & Mechanical Verification

### 3.1 Asymmetric Editorial CSS Spine
```css
:root, [data-theme="dark"] {
  --bg: #0B0C10; --surf: #12141B; --surf2: #191C26;
  --ink: #F8FAFC; --ink2: #CBD5E1; --muted: #94A3B8;
  --cta: #B84309; --cta-h: #CC4D0E; --focus: #FF8A4C;
  --rim: rgba(248, 250, 252, 0.14); --rim-lit: rgba(248, 250, 252, 0.42);
  --font-display: "Plaza", "Instrument Sans", system-ui, sans-serif;
  --font-ui: "Instrument Sans", system-ui, sans-serif;
  --spring: cubic-bezier(0.22, 1, 0.36, 1);
}
[data-theme="light"] {
  --bg: #F8FAFC; --surf: #FFFFFF; --surf2: #F1F5F9;
  --ink: #0F172A; --ink2: #334155; --muted: #475569;
  --focus: #B84309; --rim: rgba(15, 23, 42, 0.12); --rim-lit: rgba(15, 23, 42, 0.34);
}
html, body { margin: 0; min-height: 100dvh; background: var(--bg); color: var(--ink); font-family: var(--font-ui); overflow-x: clip; }
.wrap { max-width: 1240px; margin: 0 auto; padding: 0 clamp(20px, 4vw, 48px); }
.hero { display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1.25fr); gap: clamp(32px, 5vw, 72px); align-items: center; padding: clamp(56px, 8vh, 112px) 0; }
@media (max-width: 860px) { .hero { grid-template-columns: 1fr; } }
h1 { font: 300 clamp(40px, 5.5vw, 68px)/1.02 var(--font-display); letter-spacing: -0.01em; margin: 16px 0; text-wrap: balance; }
.lede { max-width: 44ch; font-size: 17px; line-height: 1.55; color: var(--ink2); text-wrap: pretty; }
.num { font-variant-numeric: tabular-nums; }
.sl-cta { border-radius: 999px; background: var(--cta); color: #FFFFFF; border: 0; min-height: 44px; padding: 0 24px; font: 600 14px/1 var(--font-ui); cursor: pointer; transition: transform 70ms var(--spring), opacity 160ms ease; }
.sl-cta:hover { background: var(--cta-h); }
.sl-cta:active { transform: scale(0.985); }
.sl-quiet { border-radius: 999px; background: transparent; color: var(--ink); border: 1px solid transparent; min-height: 40px; padding: 0 16px; cursor: pointer; transition: border-color 160ms ease, transform 70ms var(--spring); }
.sl-quiet:hover { border-color: var(--rim-lit); }
:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; } }
```

### 3.2 Mechanical Verification Checklist
- `star-unified-design-guard.sh --file <landing.html>` exits `0`.
- `interface_ux_oracle`: dual `data-theme`, `Plaza` + `Instrument Sans` + `tabular-nums`, `999px` capsules, `100dvh`, `prefers-reduced-motion`, GPU-safe transitions only, max 1 primary CTA in fold, working interactive signature figure + keyboard controls, zero `repeat(3, 1fr)` 3-card cliché, zero buzzwords/placeholders/em-dashes.
