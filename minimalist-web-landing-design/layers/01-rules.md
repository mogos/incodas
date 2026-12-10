## Layer 1: Hard Minimalist Web & Landing Laws

1. **Above-the-Fold 50-Word & Figure-First Law:**
   - Maximum ~40-50 visible words above the fold at `1440x900`.
   - At least 1 real, non-hollow hero figure (interactive SVG/product schematic/live state frame/artifact canvas) occupying >= 30% of the first viewport area (`>= 50x50`, never a tiny logo or decorative abstract blob).
   - Numbers live ON or INSIDE the figure, never duplicated in a side legend or redundant caption.
2. **One Intent, One Loud Action (`S2`):**
   - Exactly ONE filled `#B84309` Precision Capsule primary CTA (`#FFFFFF` ink only, `999px` radius, class `.btn-primary`) in the **ENTIRE HTML document** (zero duplicate `.btn-primary` or `[data-primary-cta]` buttons in the topbar, mid-page bands, or closing footer).
   - CTA label is verb + exact outcome (`"Run Local Check"`, `"Download Binary"`, `"See Live Diff"`), NEVER `"Learn More"`, `"Get Started"`, or `"Submit"`.
   - Every other action in the nav, proof bands, and closing section MUST be a quiet transparent `.btn-ghost` or `.btn-secondary` control.
3. **Dual Polarity & Zero-Slop Color Law:**
   - Support `data-theme="dark"` (Volcanic Graphite `#0B0C10`, surfaces `#12141B`/`#191C26`, ink `#F8FAFC`/`#CBD5E1`/`#94A3B8`) and `data-theme="light"` (Mineral Daylight `#F8FAFC`, surfaces `#FFFFFF`/`#F1F5F9`, ink `#0F172A`/`#334155`/`#475569`) with a clean toggle.
   - **BANNED:** `#000000` pure black, muddy browns (`#1D1814`..`#3B322A`), `mogosflame`, purple/blue AI gradients, neon glows, gradient text, dark ink on orange.
4. **Editorial Typography & Zero Mono Law:**
   - Display headline: `font: 300 clamp(40px, 6vw, 72px)/1.02 "Plaza", "Instrument Sans", sans-serif; letter-spacing: -0.01em; text-wrap: balance;`
   - Body, proof pills, counts, tables, navigation: `"Instrument Sans", system-ui, sans-serif` with `font-variant-numeric: tabular-nums` on every number and `text-wrap: pretty` on body copy (`max-width: 44ch` intro, `65ch` prose).
   - **PERMANENTLY BANNED FONTS:** `monospace`, `ui-monospace`, `DM Mono`, `Inter`, `Space Grotesk`, `Roboto`, `Arial`, `Fraunces`.
5. **Anti-Template Layout Laws:**
   - **ZERO 3-column equal-card feature grids** (`grid-template-columns: repeat(3, 1fr)` with 3 identical icon+title+text cards is banned!). Break symmetry with asymmetric editorial splits (`1.35fr 1fr`), sticky narrative rails, numbered proof bands, or full-bleed artifact frames.
   - **ZERO rule-line clutter & card-in-card border soup (`S4`):** Separate sections by generous negative space (`clamp(64px, 10vw, 140px)`) and tonal stepping, never divider lines or nested boxes. Zero `border-left: 3px` accent rails (`S3`).
   - **ZERO native `<select>`, `title=` tooltips, `window.confirm()`, emoji icons, placeholder copy (`Lorem ipsum`, `Acme Corp`, `John Doe`), buzzwords (`Elevate`, `Seamless`, `Unleash`, `Revolutionize`, `Next-Gen`), or U+2014 em dashes.**
6. **GPU-Safe Motion & Thermal Law (`S5`, `S7`):**
   - Animate ONLY `transform` and `opacity` (`<= 400ms` cubic-bezier/spring for UI; ambient atmosphere loops `40s-90s` paused offscreen). Zero `width`/`height`/`left`/`top` transitions, zero `backdrop-filter` over animated elements, mandatory `@media (prefers-reduced-motion: reduce)` complete static still, `min-height: 100dvh`, zero horizontal overflow on `390px` mobile.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.
