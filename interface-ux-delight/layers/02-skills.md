## Layer 2: Condensed UX, Designess, Elevation & Delight System

### 2.1 UX State-Machine Completeness (The States Nobody Drew)
Every interactive interface models and renders ALL applicable states explicitly via `data-state` (and every emitted `data-state` value MUST have real CSS styling, `S13`):
1. **`ready` / `default`:** One loudest signal top-left, primary commitment action bottom-right or end of action row, secondary actions quiet/transparent between them.
2. **`loading`:** Set `aria-busy="true"` (`S10`), lock button/container width to prevent layout shift, show 3 harmonic square grains (`.sl-grains`) or final-radius skeletons (zero spinner rings). Include cancel or timeout hint for long waits.
3. **`empty`:** Never a blank void. State plainly what is empty and offer ONE clear next action.
4. **`error`:** Plain-English cause + what user input/data survived + immediate `Retry` action. Never `"An error occurred"`. Never drop unsaved user input on failure.
5. **`stale` / `offline`:** Explicit connectivity banner + human relative timestamp (`18s ago`, `3m ago`) with exact ISO timestamp in `data-tip`.
6. **`armed` (Destructive Safety, `S12`):** Any irreversible delete/revoke/purge uses inline two-step confirmation with `data-agent-confirm="required"`: click 1 arms (`Confirm Delete` in `#DC2626` + `Cancel`, auto-disarm after `4.5s` or `Escape`). Never `window.confirm()`.

### 2.2 Keyboard & Accessibility Contract (`S10`, `S11`)
- Every open dialog, drawer, popover, or custom dropdown closes on `Escape` and restores focus to its trigger.
- Every `role="tablist"` supports `ArrowLeft` / `ArrowRight` (or `ArrowUp`/`ArrowDown`), `Home`, `End`, and updates `aria-selected="true"`.
- Every custom `role="listbox"` / dropdown supports `ArrowDown`, `ArrowUp`, `Enter`, `Escape`, and `aria-expanded`.
- Every shortcut hint shown in UI (`Esc`, `/`, `K`) MUST have a working `keydown` handler (zero liar shortcuts, `S11`).
- Never put `aria-live` on rapidly ticking SVGs/charts; use calm `aria-live="polite"` only on settled status/toast regions (`S10`).
- Sticky rails or headers anchoring overlays MUST declare an explicit `z-index` so overlays never paint beneath later siblings.

### 2.3 Elevation & Subtraction (Design Elevation Flow)
- **5-Second Squint Test:** Cover everything below the title; a stranger immediately knows what this surface is, whether anything is wrong, and the next action.
- **Decision Distance:** At most 2 eye jumps from loudest fact to primary action.
- **Deletion Pass:** Test every caption, border, divider, badge, and helper sentence: if removing it costs the user nothing, delete it. Never write a caption that restates an adjacent chart or legend.
- **Break Template Symmetry:** Avoid 3 identical equal-height cards or generic "big-number-over-tiny-caps" strips when an editorial asymmetric layout or structured table communicates faster.

### 2.4 Spatial & Designess Contracts
- **Bottom-Stack Arbitration:** At most 2 transient items (toast/reply/bar) stacked above a composer (`8px` gap); overflow collapses to a `+N` capsule; modals suspend the stack (`inert`).
- **Elevation Tiers:** At most 3 tiers (`E1` ground, `E2` calm surface, `E3` active overlay/dialog; max ONE `E3` on screen).
- **Presence Beads:** Human = `50%` circle; Agent = `25%` rounded square (`0.92d`) + visible `"agent"` text.
- **Spatial Readiness:** One panel = one job, `>= 16px` readable body, `>= 44px` touch/ray targets, zero hover-only critical actions.

### 2.5 Earned Delight (9 Bounded Families, Zero Debt First)
Only add delight that carries real state, passes the deletion test, and respects `prefers-reduced-motion`:
- `orientation` (instant spatial cue on first entry), `progress` (honest stage/step progress), `recovery` (dignified undo/restore with timed window), `success` (calm settled confirmation, no `!`), `microinteraction` (`70ms` tactile press `scale(0.985)` + crisp hover rim), `power-user` (working keyboard shortcuts + filter chips), `memory` (persisted theme/filter state across reloads).
- Never joke inside failure/data-loss flows. Never add hover-only fluff.
