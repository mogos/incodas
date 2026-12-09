## Layer 3: Verification Gates & Execution Commands

1. **Base Health & Fresh-Clone G3 Falsifier:**
   - Capture clean `base_sha` before auditing (`git rev-parse HEAD` + `git status --short` empty).
   - Every landed epic MUST pass `falsify.sh <repo> <candidate-sha> <adapter> <P>` (parent-swap proves new tests fail on `P` and pass on `C`, `skip = 0`, `total > 0`).
2. **Roadmap T7a Verification:**
   - `mogos.roadmap/3`: `mogos roadmap check <file>` + `mogos roadmap verify <file> --only <id>`.
   - `mogos.roadmap-outcomes/1`: `mogos roadmap validate <file>` + `mogos roadmap verify <file> --item <id>`.
3. **Magic & Trust (`MT rc0`) & Em-Dash Fence:**
   - Never hand-type signed `MT rc0` lines; run `mogos mt` on operator-facing ships and `em-dash-guard.sh --file <artifact>` exit `0`.
4. **Disjointness Check:**
   - Verify `pairwise_overlap(owned_paths) == 0` across all parallel epics in every wave before dispatching lanes.
