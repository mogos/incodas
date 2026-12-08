## Layer 4: Contrastive Landing Exemplars + Pre-Flight Anchor

### Exemplar 1 (WRONG -> RIGHT): Editorial Verdict Fold vs Generic SaaS Slop
**WRONG:**
```html
<section style="text-align:center; background:linear-gradient(135deg,#6366f1,#a855f7); font-family:Inter;">
  <h1>Unleash Seamless Next-Gen Verification</h1>
  <p>Our powerful AI platform revolutionizes your workflow with cutting-edge reliability.</p>
  <button>Get Started</button><button>Learn More</button>
</section>
<div style="display:grid; grid-template-columns:repeat(3,1fr);">
  <div class="card">Fast</div><div class="card">Secure</div><div class="card">Scalable</div>
</div>
```
**RIGHT:**
```html
<section class="hero wrap">
  <div>
    <span class="proof-pill num">0.4 ms median check</span>
    <h1>Prove invariants before merge.</h1>
    <p class="lede">Write one state model. Check safety and liveness offline with verifiable certificates.</p>
    <div class="hero-actions">
      <a class="sl-cta" href="#install">Install CLI</a>
      <a class="sl-quiet" href="#proof" data-tip="Inspect a real counterexample trace">Read a counterexample</a>
    </div>
  </div>
  <figure class="hero-stage" aria-label="Interactive state-model verification preview">
    <!-- Interactive SVG schematic + clickable state switcher showing live reachable states & verdict -->
  </figure>
</section>
```
Notice: verdict with a period, proof pill above headline, under 30 words above fold, single `#B84309` outcome CTA, interactive signature figure (`>= 30%` fold area), asymmetric `1.05fr 1.25fr` split, zero 3-card cliché.

### Exemplar 2 (WRONG -> RIGHT): Interactive Asymmetric Proof Section vs Static Feature Cards
**WRONG:** Three identical cards repeating "Fast / Accurate / Offline" with emoji icons.
**RIGHT:** A 2-column asymmetric interactive switcher (`role="tablist"` with `ArrowLeft`/`ArrowRight` + `Escape`) where selecting a step updates a live annotated SVG/artifact frame and tabular metric deltas in real time.

### Exemplar 3 (WRONG -> RIGHT): Minimal Risk-Reversal CTA & Clean Footer
**WRONG:** Four-column footer with 24 placeholder links and a form with `"Submit"` + `window.alert("Subscribed!")`.
**RIGHT:** Quiet closing band repeating the single primary CTA beside plain risk reversal (`"Apache-2.0. Runs offline. No account required."`) and a single-row footer with 3 real links.

---

## Pre-Flight Anchor (Verify Before Returning)
- [ ] `data-theme="dark"` on `<html>` + working Dark (`#0B0C10`) / Light (`#F8FAFC`) toggle
- [ ] `Plaza` display headline (verdict with a period, tight tracking) + `Instrument Sans` (`tabular-nums`); ZERO `monospace`, `Inter`, `Space Grotesk`, `Roboto`, `Arial`, `#000000`, purple gradients
- [ ] Under 50 words above the fold + real interactive signature `<figure>` / `<svg>` carrying >= 30% of the fold with numbers ON the figure
- [ ] Exactly ONE filled `#B84309` `#FFFFFF` `999px` primary CTA above the fold with outcome verb (never "Learn More" / "Get Started")
- [ ] Asymmetric editorial layout; ZERO 3-column equal-card grid (`repeat(3, 1fr)`), ZERO `border-left: 3px`, ZERO card-in-card borders
- [ ] Interactive proof switcher with `role="tablist"` + keyboard `Arrow`/`Escape` handlers + `data-tip` custom tooltips (zero native `title=`)
- [ ] GPU-safe `transform`/`opacity` transitions ONLY + `@media (prefers-reduced-motion: reduce)` + `min-height: 100dvh`
- [ ] Zero buzzwords (`Elevate`/`Seamless`/`Unleash`/`Next-Gen`/`Revolutionize`), zero placeholders, zero emoji icons, zero U+2014 em dashes
