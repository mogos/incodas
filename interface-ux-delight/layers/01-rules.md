## Layer 1: Hard Interface Laws & Anti-Slop Fences (S1 to S14)

### 1.1 Dual-Polarity Color Law (`star-unified`)
Every interface supports `data-theme="dark"` (default on `<html>`) and `data-theme="light"` with a working toggle:
- **Dark (Volcanic Graphite):** ground `#0B0C10`, surface `#12141B`, surface-2 `#191C26`, ink `#F8FAFC`, secondary `#CBD5E1`, muted `#94A3B8`.
- **Light (Mineral Daylight):** ground `#F8FAFC`, surface `#FFFFFF`, surface-2 `#F1F5F9`, ink `#0F172A`, secondary `#334155`, muted `#475569`.
- **Primary CTA (Precision Capsule):** `#B84309` with `#FFFFFF` ink ONLY (`5.46:1`). **Strictly MAX 1 filled primary CTA (`.btn-primary` / `[data-primary-cta]`) in the ENTIRE HTML document (`S2`)**; topbar, toolbar, modal, and footer triggers MUST use background-free `.btn-secondary` or `.btn-ghost` (never duplicate `.btn-primary`). Never dark ink on orange/amber.
- **Destructive:** `#DC2626` (hover `#B91C1C`) with `#FFFFFF` ink.
- **Focus Ring:** `2px solid` `#FF8A4C` (dark) / `#B84309` (light), `outline-offset: 2px`.
- **Semantic Accents:** Cobalt `#3B82F6`/`#60A5FA`, Teal `#14B8A6`, Emerald `#10B981`, Amber `#F59E0B`, Coral `#F43F5E`, Violet `#8B5CF6`.
- **BANNED COLORS:** `#000000` (pure black), muddy browns (`#1D1814`, `#251F1A`, `#2E2721`, `#3B322A`), `mogosflame`, purple/blue AI gradients, neon outer glows.

### 1.2 Zero Mono & Typography Law
- **Display titles:** `font: 300 42px/1.04 "Plaza", "Instrument Sans", sans-serif; letter-spacing: 0em;`
- **All UI text, metrics, tables, pills, counts, keycaps, badges:** `"Instrument Sans", system-ui, sans-serif` with `font-variant-numeric: tabular-nums` on every number, metric, delta, timestamp, and table cell (`S9`).
- **PERMANENTLY BANNED FONTS:** `monospace`, `ui-monospace`, `DM Mono`, `JetBrains Mono`, `Courier`, `Inter`, `Space Grotesk`, `Roboto`, `Arial`, `Fraunces`. Never emit `monospace` anywhere in CSS or HTML.
- **Measure:** Cap intros at `44ch`, prose at `65ch`.

### 1.3 Shape, Geometry & Zero-Native-Chrome Law
- **Capsules (`border-radius: 999px`):** Actions, tabs, filter pills, switches, AND custom dropdown triggers (`white-space: nowrap`).
- **Rectangles (`border-radius: 12px`):** Text inputs and textareas (`padding: 0 16px`), never capsules.
- **Icon buttons:** `border-radius: 50%`, `display: inline-grid; place-items: center;`, `>= 24px` desktop (`S8`), `>= 44px` on `@media (pointer: coarse)`.
- **Heights:** `{32px S, 40px M, 48px L}` desktop (`delta-h = 0` on sibling controls in a row).
- **Viewport height:** Use `min-height: 100dvh`, never `100vh`. Zero horizontal overflow (`HSCROLL`).
- **BANNED NATIVE CHROME:** Zero `<select>`, zero unstyled native `<input type="checkbox|radio|range">`, zero `window.confirm()`, zero `alert()`, zero native `title="..."` attributes on buttons/links/inputs (use custom `data-tip="..."` optical tooltips instead).

### 1.4 Starlight Edges, Anti-Slop & Thermal Motion Law
- **Zero Standing Borders & Card Soup (`S4`):** Separate surfaces by tonal stepping (`#0B0C10 -> #12141B -> #191C26`), never nested bordered boxes.
- **Zero Left Accent Rails (`S3`):** Never use `border-left: 3px solid ...` or colored left strips on cards/rows.
- **Background-Free Starlight Controls:** Secondary buttons, tabs, filter pills, dropdown triggers, and icon buttons rest and hover with `background: transparent`; perimeter highlight communicates hover.
- **Zero Debug/Simulator Chrome (`S1`):** Never put `"Simulate error"`, `"Next phrase"`, `"Tick 1"`, `"+10%"`, `"Reset view"`, or `"pro"` pricing badges inside production widgets.
- **GPU-Safe Motion Only (`S5`, `S7`):** Animate ONLY `transform` and `opacity` (`<= 400ms` cubic-bezier/spring). NEVER transition `width`, `height`, `left`, `top`, `flex-basis`, or `box-shadow`. Zero idle `requestAnimationFrame`. Zero `backdrop-filter` over animated canvases (`blur <= 16px` max).
- **Mandatory Reduced Motion (`S7`):** Include `@media (prefers-reduced-motion: reduce)` that neutralizes animation/transition durations and renders the complete settled state.
- **Copy Law:** Zero U+2014 em dashes. Zero placeholders (`Lorem ipsum`, `John Doe`, `Acme Corp`). Zero raw `rcp_` IDs on operational UI. Zero cheerleader exclamations (`"Success!"`).
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.
