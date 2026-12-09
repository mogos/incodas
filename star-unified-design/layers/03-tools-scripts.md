## Layer 3: Tools, Scripts, and Verification

### Generators and guards
- `star-unified-design-guard.sh`: the mechanical design guard. Run it against every generated HTML surface before returning; a guard failure means fix the surface, never weaken the surface to pass around the guard.
- `check-html.ts`: the HTML checker for structure and banned constructs. Treat its reports the same way: fix the markup, keep the laws.

### Token reference (copy exactly)
- Dark: `--star-bg: #0B0C10; --star-s1: #12141B; --star-s2: #191C26; --star-ink: #F8FAFC; --star-muted: #94A3B8; --star-cta: #B84309; --star-danger: #DC2626;`
- Light: `--star-bg: #F8FAFC; --star-s1: #FFFFFF; --star-s2: #F1F5F9; --star-ink: #0F172A; --star-muted: #475569; --star-cta: #B84309; --star-danger: #DC2626;`

### Pre-flight self-check (before returning any surface)
- [ ] `<html data-theme="dark">` default, working dark/light toggle, both token scopes complete
- [ ] Plaza display rule exact; Instrument Sans is the only text face; `tabular-nums` on body; zero banned font names anywhere
- [ ] Capsules `999px` with `white-space: nowrap`; icon buttons `50%` with `1.5px`-stroke SVG in `viewBox="0 0 24 24"`; inputs `12px`
- [ ] Zero native `<select>`, checkbox, radio, range, or `title="..."`; custom buttons carry `data-tip`, labels, and focus-visible rings; no `outline: none` without an equal `:focus-visible` replacement; modal focus trap and return-to-trigger wired
- [ ] Viewport meta present; below 720px layout stacks in one column, 720px to 1100px uses two columns, tables scroll only inside their region, and every control hit area is at least 44px
- [ ] Exactly one `.sl-cta` (`#B84309` fill, `#FFFFFF` ink) per view; destructive `#DC2626` with `#FFFFFF` ink only when required
- [ ] Zero `#000000`, zero muddy browns, zero retired tokens, zero purple gradients, zero standing wireframe borders
- [ ] Zero U+2014 em dashes, zero idle animation loops, `prefers-reduced-motion` honored
- [ ] Names use leading-S Title Case (`Starfab`, `Starscript`, `Starchat`, `Staricons`, `Starkit`, `Mainstar`)

### Quick grep audit (run mentally or with grep on the draft file)
Search the draft for: `monospace`, `#000000`, `<select`, `type="checkbox"`, `type="radio"`, `type="range"`, `title=`, and any hex from the muddy brown list. Any hit is a defect to remove, not a style to keep. Confirm required substrings for the task (for example `data-theme`, `Instrument Sans`, `999px`, `#0B0C10`, `#B84309`) are present in the emitted block.

### Editing discipline
- Change tokens in the token scopes only; never patch a component hex to fix a polarity. Re-run the guard after every token or shape change.
