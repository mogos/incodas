# Layer 02: Compressed Craft Skills (Optical Weight, Geometry & Silhouette Clarity)

- **Ink-Density Harmonization (16px DPR=1 Target: 12%..26%):**
  - Ultra-sparse glyphs (minus, check, chevrons, slash, close): stroke-width `1.85..2.1u`.
  - Standard balanced glyphs (home, shield, bell, lock, folder, search): stroke-width `1.5u`.
  - Dense multi-line glyphs (grid, table, server-rack, circuit, qr-code, calendar-range): stroke-width `0.95..1.25u`.
- **Corner & Join Geometry:**
  - Outer rectangles use consistent corner radii (`rx="2"` or `rx="2.5"`).
  - Interior detail dividers maintain `>= 2.0u` air gap from outer walls so negative space stays legible at 16px.
- **Silhouette Instant Recognition (50ms Test):**
  - Limit primary shape count to `2..6` clean primitives (`<path>`, `<circle>`, `<rect>`, `<line>`).
  - Avoid decorative micro-dots (`r < 0.75`) or redundant overlapping lines that muddle 16px rasterization.
- **Optical Compensation Table:**
  - Circular shapes extend `~0.5u` past square shapes (`r=8.5..9` vs `16x16` square) to feel optically equal in area.
  - Directional arrows, play triangles, and sign-in/out glyphs shift `0.5u..1.25u` toward their visual tail so centroid sits at `(12, 12)`.
