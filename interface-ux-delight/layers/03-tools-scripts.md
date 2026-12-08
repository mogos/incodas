## Layer 3: Interface Skeleton, Reusable Micro-Patterns & Mechanical Gates

### 3.1 Canonical CSS Token Spine (Embed When Standalone)
```css
:root, [data-theme="dark"] {
  --star-bg: #0B0C10; --star-surface: #12141B; --star-surface-2: #191C26;
  --star-ink: #F8FAFC; --star-ink-2: #CBD5E1; --star-muted: #94A3B8;
  --star-cta: #B84309; --star-cta-hover: #CC4D0E; --star-danger: #DC2626;
  --star-focus: #FF8A4C; --star-ok: #10B981; --star-warn: #F59E0B;
  --star-rim: rgba(248, 250, 252, 0.14); --star-rim-lit: rgba(248, 250, 252, 0.42);
  --star-font-display: "Plaza", "Instrument Sans", system-ui, sans-serif;
  --star-font-ui: "Instrument Sans", system-ui, sans-serif;
  --star-spring: cubic-bezier(0.22, 1, 0.36, 1);
}
[data-theme="light"] {
  --star-bg: #F8FAFC; --star-surface: #FFFFFF; --star-surface-2: #F1F5F9;
  --star-ink: #0F172A; --star-ink-2: #334155; --star-muted: #475569;
  --star-focus: #B84309; --star-rim: rgba(15, 23, 42, 0.12); --star-rim-lit: rgba(15, 23, 42, 0.34);
}
*, *::before, *::after { box-sizing: border-box; }
html, body { margin: 0; min-height: 100dvh; background: var(--star-bg); color: var(--star-ink); font-family: var(--star-font-ui); }
.num, td[data-num], .metric { font-variant-numeric: tabular-nums; }
.sl-cta { border-radius: 999px; background: var(--star-cta); color: #FFFFFF; border: 0; min-height: 40px; padding: 0 20px; font: 600 14px/1 var(--star-font-ui); cursor: pointer; transition: transform 70ms var(--star-spring), opacity 160ms ease; }
.sl-cta:hover { background: var(--star-cta-hover); }
.sl-cta:active { transform: scale(0.985); }
.sl-quiet { border-radius: 999px; background: transparent; color: var(--star-ink); border: 1px solid transparent; min-height: 40px; padding: 0 16px; cursor: pointer; transition: border-color 160ms ease, transform 70ms var(--star-spring); }
.sl-quiet:hover { border-color: var(--star-rim-lit); }
.sl-field { border-radius: 12px; background: var(--star-surface-2); color: var(--star-ink); border: 1px solid var(--star-rim); min-height: 40px; padding: 0 16px; font: 400 14px/1.4 var(--star-font-ui); }
:focus-visible { outline: 2px solid var(--star-focus); outline-offset: 2px; }
@media (pointer: coarse) { .sl-cta, .sl-quiet, .sl-icon-btn { min-height: 44px; min-width: 44px; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; } }
```

### 3.2 Custom Optical Tooltip Pattern (`data-tip`, Zero Native `title=`)
Use `data-tip="Exact detail"` on controls (NEVER `title="..."`) with a single floating `[role="tooltip"]` element positioned via `transform: translate3d(...)`, dismissed on `Escape` and `mouseleave`/`blur`, hidden on touch (`matchMedia('(pointer: coarse)')`).

### 3.3 Inline Two-Step Destructive Arming (`S12`)
```js
function armDelete(btn, onConfirm) {
  if (btn.dataset.armed === "true") {
    clearTimeout(btn._disarmTimer);
    btn.dataset.armed = "false";
    onConfirm();
    return;
  }
  btn.dataset.armed = "true";
  btn.textContent = "Confirm Delete";
  btn.classList.add("sl-danger");
  btn._disarmTimer = setTimeout(() => disarmDelete(btn), 4500);
}
```
Required attribute on the destructive control: `data-agent-confirm="required"`. Always pair with an adjacent `Cancel` button and `Escape` disarm listener.

### 3.4 Mechanical Pre-Ship Gates
1. `star-unified-design-guard.sh --file <surface.html>` (exit 0: zero mono, zero banned fonts, zero `#000000`, zero muddy brown, zero `<select>`, zero em dash).
2. `interface_ux_oracle` checks: `data-theme`, `Instrument Sans`, `tabular-nums`, `999px` capsules, `12px` fields, `prefers-reduced-motion`, GPU-safe transitions only, `aria-busy` on loading, `data-agent-confirm="required"` on destructive actions, `data-tip` tooltips (zero native `title=`), keyboard `Escape`/Arrow handlers, single primary CTA, zero `border-left: 3px`, zero debug chrome.
