## Layer 4: Many-Shot Contrastive Exemplars + Pre-Flight Anchor

### Exemplar 1 (WRONG -> RIGHT): Custom Capsule Dropdown & Filter Bar (Zero `<select>`, Zero Native `title`)
**WRONG:**
```html
<select id="env"><option>Production</option><option>Staging</option></select>
<button title="Refresh data" style="font-family: monospace; background: #000000;">Refresh</button>
```
**RIGHT:**
```html
<div class="sl-dropdown" data-state="closed">
  <button type="button" class="sl-quiet sl-dropdown-trigger" aria-haspopup="listbox" aria-expanded="false" data-tip="Switch target environment (E)">Environment: Production</button>
  <ul class="sl-dropdown-menu" role="listbox" hidden>
    <li role="option" aria-selected="true" tabindex="0">Production</li>
    <li role="option" aria-selected="false" tabindex="-1">Staging</li>
  </ul>
</div>
<button type="button" class="sl-quiet" data-tip="Reload latest status (R)" aria-label="Reload latest status">Reload</button>
```
JS handles click toggle, `ArrowDown`/`ArrowUp` option navigation, `Enter` select, and `Escape` close returning focus to trigger.

### Exemplar 2 (WRONG -> RIGHT): Destructive Action with Inline Arming & Undo Toast (`S12`)
**WRONG:**
```js
deleteBtn.onclick = () => { if (window.confirm("Are you sure?")) removeKey(id); };
```
**RIGHT:**
```html
<div class="action-row" data-state="idle">
  <button type="button" class="sl-quiet" id="cancel-del" hidden>Cancel</button>
  <button type="button" class="sl-quiet" id="del-key" data-agent-confirm="required" data-armed="false" data-tip="Revoke API key permanently">Revoke Key</button>
</div>
<div role="status" aria-live="polite" class="sl-toast" id="undo-toast" hidden>
  <span>Key staging-04 scheduled for revocation.</span>
  <button type="button" class="sl-quiet" id="undo-btn">Undo</button>
</div>
```
Click 1 arms (`Confirm Revoke` in `#DC2626`, reveals `Cancel`, sets `4.5s` disarm timer + `Escape` listener). Click 2 commits and shows a calm undo toast (no `!`).

### Exemplar 3 (WRONG -> RIGHT): Honest Loading, Empty, Error States & Tabular Metrics (`S9`, `S10`)
**WRONG:**
```html
<div class="card" style="border-left: 3px solid #3B82F6; font-family: Inter;">
  <div class="spinner">Loading...</div>
  <p>An error occurred!</p>
</div>
```
**RIGHT:**
```html
<section class="sl-panel" id="jobs-view" data-state="loading" aria-busy="true">
  <div class="state-loading"><span class="sl-grains" aria-hidden="true"><i></i><i></i><i></i></span><span>Syncing deployment queue</span></div>
  <div class="state-empty" hidden><p>No active deployments in this workspace.</p><button type="button" class="sl-cta">Deploy Build</button></div>
  <div class="state-error" role="alert" hidden><p>Could not reach the release controller. Your draft configuration is still saved locally.</p><button type="button" class="sl-quiet" id="retry-btn">Retry Sync</button></div>
  <table class="state-ready" hidden><tbody><tr><td>api-edge</td><td class="num">142 ms</td><td class="num" data-tip="UTC 14:22:08">2m ago</td></tr></tbody></table>
</section>
```
Notice: zero `border-left: 3px`, zero spinner, `aria-busy="true"` while loading (`false` when settled), `tabular-nums` on every number, relative timestamp with exact UTC in `data-tip`, and plain-English error with local-preservation reassurance + Retry.

### Exemplar 4 (WRONG -> RIGHT): Accessible Keyboard Tabs + Single Primary CTA (`S2`, `S11`)
**WRONG:** Two bright `#B84309` buttons side by side and `<div>` tabs with `onclick` only.
**RIGHT:** One `<button class="sl-cta">` primary action per fold; `<div role="tablist">` with `<button role="tab" aria-selected="true|false">` handling `ArrowLeft`/`ArrowRight`/`Home`/`End` and `Escape` for any open drawer.

---

## Pre-Flight Anchor (Check Every Line Before Returning)
- [ ] `data-theme="dark"` on `<html>` + working Dark (`#0B0C10`) / Light (`#F8FAFC`) toggle
- [ ] `Plaza` (display) + `Instrument Sans` (`tabular-nums`); ZERO `monospace`, `Inter`, `Roboto`, `Arial`, `#000000`, muddy browns
- [ ] `999px` capsules for actions/tabs/pills/switches/dropdown triggers; `12px` rects for inputs; `min-height: 100dvh`; `>= 44px` coarse touch targets
- [ ] Max 1 filled `#B84309` primary CTA per viewport; zero `border-left: 3px`; zero card-in-card border soup; background-free hover on quiet controls
- [ ] Zero `<select>`, zero `window.confirm()`, zero native `title=` on controls (use `data-tip`)
- [ ] Explicit `loading` (`aria-busy="true"`, 3 grains), `empty` (1 next action), `error` (cause + saved-state + Retry), and `data-agent-confirm="required"` inline arming on destructive actions
- [ ] Working `Escape` and `Arrow` keyboard handlers matching any displayed shortcuts
- [ ] GPU-safe `transform`/`opacity` transitions `<= 400ms` ONLY + `@media (prefers-reduced-motion: reduce)` neutralizer
- [ ] Zero debug/simulator chrome, zero placeholder names, zero U+2014 em dashes
