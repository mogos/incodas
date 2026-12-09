## Layer 2: Skills, Information Architecture, and Build Procedure

### Build procedure (every surface, in order)
1. Declare `<html lang="en" data-theme="dark">`, the two token scopes, `body` font `"Instrument Sans"` with `font-variant-numeric: tabular-nums`, and the Plaza display title rule before any component CSS.
2. Lay out information architecture first: one `header` (wordmark or view title plus polarity toggle and the single primary CTA), one `main`, and sections ordered by decision priority (status strip, primary table or figure, supporting detail). One primary CTA per view; destructive actions sit apart from it.
3. Assign shape by role before styling color: capsules (`999px`, `white-space: nowrap`) for buttons, tabs, filter pills, toggles, and dropdown triggers; circles (`50%`) for icon-only buttons; `12px` rectangles for text inputs and textareas.
4. Separate containers with tonal steps only. If a border seems necessary, step the surface token instead (`--star-bg` to `--star-s1` to `--star-s2`).
5. Wire custom controls as buttons with `data-tip` tooltips, keyboard handling, and focus-visible rings (Layer 1, sections 6 and 7). Never fall back to a native select, checkbox, radio, range input, or `title` attribute.
6. Run the pre-flight self-check in Layer 3, then return only the fenced `html` block the task asks for.

### Information architecture patterns
- KPI strip: a row of metric cells on `--star-s1` over `--star-bg`, numbers in Instrument Sans tabular-nums at display-adjacent size, labels in muted ink. No card outlines; cell separation is spacing plus the tonal step.
- Status table: header row in muted ink, rows on transparent over the surface token, numeric columns right-aligned with tabular-nums, status conveyed by text plus a token-colored dot, never by color alone.
- Filter bar: a `role="tablist"` row of background-free `.sl-lit` pills (`999px`) with the active pill showing ink text on `--star-s2`; pair it with at most one `12px` text search input with a real label.
- Modal card: centered panel on `--star-s1` over a dimmed ground, title in Plaza, one `#DC2626` destructive capsule with `#FFFFFF` ink when the action is destructive, one background-free cancel pill, Escape dismisses.
- Responsive stacking: below 720px the header wraps (title first, then polarity toggle and CTA as whole capsules), the KPI strip becomes one column, the filter pill row wraps by whole pills, and tables scroll inside their region only. Above 1100px the full strip and table layout returns. DOM order is always the narrow-width reading order, so stacking never reorders meaning.

### Accessibility skills
- Polarity toggle is a capsule button that flips `data-theme` on `<html>` and updates `aria-pressed`; both token scopes must be complete before shipping.
- Tooltips are optical (`data-tip` styled on hover and `:focus-visible`), mirrored into `aria-label` or visually hidden text so they are not hover-only information.
- Respect `prefers-reduced-motion: reduce` (disable transitions), keep a visible focus ring in both polarities, and ensure the single primary CTA is reachable and named by its outcome verb.
- Icons: inline SVG, `viewBox="0 0 24 24"`, `1.5px` stroke, geometry inside `x=5..19, y=5..19`, `aria-hidden="true"` when the button already has a text or aria name.
- Keyboard and focus discipline: tablist pills respond to ArrowLeft, ArrowRight, Home, and End with roving tabindex; Escape closes menus, dropdowns, and modals; a modal traps Tab internally and returns focus to its trigger; every interactive element shows a `:focus-visible` ring in both polarities and no rule pairs `outline: none` with a weaker replacement.

### TSX / Astro adaptation
- Keep the same token scopes and class names (`.sl-cta`, `.sl-lit`, pill and input classes) in component CSS or a scoped style block; map `data-theme` from component state onto the root element; handlers call `aria-pressed` / `aria-selected` updates rather than toggling native form controls.
