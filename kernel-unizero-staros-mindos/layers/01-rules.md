## Layer 1: Hard Ring-0 Kernel Laws (Unizero ABI v1 / StarOS / MindOS)

### 1.1 Three-Layer Open-vs-Private Boundary Law
```text
+----------------------------------------------------------------------+
| Layer 2 PRIVATE: MindOS (profile uz-asi, unbounded AI floor)         |
|   GPU-resident cognitive runtime, 32 KiB GPU arena SPSC syscall ring,|
|   P0..P3 locked memory + SiPhoton, 4D CoW UniFork (<= 5 ms),         |
|   85/15 calm spatial canvas, zero local weights in Phase A.          |
+----------------------------------------------------------------------+
| Layer 1 PRIVATE: StarOS (profile uz-cloud-hd <= 64 MB)               |
|   Bare-metal HD shell, compositor, native apps, SHFB seqlock mirror, |
|   UVPT viewport mailbox, binding strictly via Unizero ABI v1.        |
+----------------------------------------------------------------------+
                     | Unizero ABI v1 (W^X, caps, 5-tier profiles)
                     v
+----------------------------------------------------------------------+
| Layer 0 OPEN (MIT OR Apache-2.0): Unizero (libunizero, *.uni.ts)     |
|   Ring-0 S0 microkernel floor: VMM/W^X, CapTable/IPC, 256-CPU SMP,   |
|   crash-atomic UNIKV01, VFS/UniFork, Ring-3 ELF, UZBC v1, A/B OTA.   |
+----------------------------------------------------------------------+
```
- **Zero Legacy Token Leak in OPEN `Unizero`:** Never emit `Star*` or `Mainstar` strings inside OPEN `Unizero` kernel code (`check-zero-star.py --strict-all`). Retired names banned everywhere: `Uni OS`, `UniOS`, monolithic `std`, `libunistring`, `RECUP`.
- **Zero Private Leakage Downward:** Commercial shells, desktop apps, and MindOS weights NEVER enter `mogos/unizero`.

### 1.2 Frozen Unizero ABI v1 Constants & Error Codes (EXACT VALUES)
| Constant | Exact Value | Meaning |
|---|---:|---|
| `UNIZERO_ABI_VERSION` | `1` | Frozen ABI version checked at boot/floor admission |
| `UNIZERO_PAGE_BYTES` | `4096` | Canonical 4 KiB page alignment granularity |
| `UNIZERO_GPU_ARENA_BYTES` | `32768` | Flat 32 KiB Ring-0 <-> GPU SPSC syscall arena |
| `UNIZERO_MAX_CPUS` | `256` | Maximum SMP CPU count (`1 <= cpu_count <= 256`) |
| `PROFILE_UZ_NANO_MAX_BYTES` | `262144` | Profile `0` (`uz-nano`, `<= 256 KB`, MCU/RV32/ESP32) |
| `PROFILE_UZ_KERNEL_MAX_BYTES` | `1048576` | Profile `1` (`uz-kernel`, `<= 1 MB`, x86_64/arm64) |
| `PROFILE_UZ_MICRO_MAX_BYTES` | `31457280` | Profile `2` (`uz-micro`, `<= 30 MB`, cloud microVM) |
| `PROFILE_UZ_CLOUD_HD_MAX_BYTES` | `67108864` | Profile `3` (`uz-cloud-hd`, `<= 64 MB`, StarOS HD) |
| `uz-asi` ceiling | `0` | Profile `4` (`uz-asi`, `0` = unbounded MindOS AI floor) |

**Capability Bitmask (`CAP_*`):**
- `CAP_READ = 1`, `CAP_WRITE = 2`, `CAP_EXEC = 4`, `CAP_IPC_SEND = 8`, `CAP_IPC_RECV = 16`, `CAP_DMA_IOMMU = 32`, `CAP_LIVE_APPLY = 64`, `CAP_FORK_COW = 128`.
- **Canonical Upper-Layer Admission Masks:**
  - `STAROS_HD_REQUIRED_CAPS = CAP_READ | CAP_WRITE | CAP_IPC_SEND | CAP_IPC_RECV` (`27`) on profile `3` (`uz-cloud-hd`).
  - `MINDOS_ASI_REQUIRED_CAPS = CAP_READ | CAP_WRITE | CAP_IPC_SEND | CAP_IPC_RECV | CAP_DMA_IOMMU | CAP_FORK_COW` (`187`) on profile `4` (`uz-asi`).

**Deterministic Ring-0 Error Codes (`UZ_*`):**
- `UZ_OK = 0`
- `UZ_ERR_DENIED = -1` (missing capability, rights escalation, or stale generation)
- `UZ_ERR_WX_VIOLATION = -2` (writable AND executable simultaneously at any ring)
- `UZ_ERR_BOUNDS = -3` (bad ABI version, `cpu_count < 1 || cpu_count > 256`, `bytes <= 0`, invalid ring `< 0 || > 3`, out-of-range slot/offset, invalid profile `< 0 || > 4`)
- `UZ_ERR_PROFILE_CEILING = -4` (`ceiling > 0 && image_bytes > ceiling`)
- `UZ_ERR_BAD_MAGIC = -5` (corrupt superblock/header magic, invalid CRC, or torn frame)

### 1.3 Non-Negotiable Kernel Invariants
1. **Strict `W^X` at Every Ring:** `(flags & CAP_WRITE) !== 0 && (flags & CAP_EXEC) !== 0` MUST return `UZ_ERR_WX_VIOLATION (-2)`. Executable text segments require `CAP_READ | CAP_EXEC` without `CAP_WRITE`; writable data segments require `CAP_READ | CAP_WRITE` without `CAP_EXEC`.
2. **Monotonic Capability Attenuation & ABA Generation Guard:**
   - Derived child rights MUST satisfy `child >= 0 && parent >= 0 && (child & ~parent) === 0`. Escalation returns `UZ_ERR_DENIED (-1)`.
   - Every capability handle carries `(slot, generation, rights)`. Lookup MUST verify `slot` in bounds, `entry.live === true`, `entry.generation === handle.generation`, and `(entry.rights & required) === required`. Revocation sets `live = false` and increments `generation = generation + 1`.
3. **Crash-Atomic `UNIKV01` Dual-Superblock Selection:**
   - Two slots A and B each hold `(valid_magic, crc_ok, generation)`. A slot is admissible ONLY if `valid_magic && crc_ok`.
   - If neither slot is valid -> return `UZ_ERR_BAD_MAGIC (-5)`.
   - If exactly one is valid -> pick that slot. If both valid -> pick the strictly higher `generation` (tie goes to slot A).
4. **Tear-Free `SHFB` Seqlock & 32 KiB GPU Arena SPSC Ring:**
   - Seqlock read is valid ONLY when `(seq_start & 1) === 0 && seq_start === seq_end` (odd sequence = writer in progress -> retry/refuse).
   - GPU SPSC ring (`capacity` slots inside `32768`-byte flat arena) is full when `((head + 1) % capacity) === tail` and empty when `head === tail`. Never overwrite unread tail entries.
5. **UniFork CoW State-Root (`<= 5 ms`) & Refcount Safety:**
   - CoW refcount decrement MUST refuse underflow (`refcount <= 0` -> `UZ_ERR_BOUNDS`). Physical page reclaims ONLY when `refcount` transitions `1 -> 0`.

### 1.4 Strict `unic` (`app/v1/0.1` + Core Parity) TS == C Byte-Identical Rules
1. **ZERO Module-Level `const` Reads Inside Functions (`SSC1203`: CRITICAL!):** In standalone `.uni.ts` programs compiled by `unic test --all-targets`, **NEVER** declare top-level `const UZ_OK = 0` and read it inside a function (`unic` refuses with `SSC1203: Core variable read is not bound to a parameter or local`). ALWAYS declare all constants **as local `const` inside each function body** (or pass them as parameters)!
2. **Untyped `for` Loop Initializer:** ALWAYS write `for (let i = 0; i < n; i = i + 1)` or `i++`, NEVER `for (let i: number = 0; ...)` (rejected by `unic`).
3. **Proven Array Narrowing (`SSC4376`):** NEVER use `arr[i]` directly in arithmetic/comparisons without narrowing: `const v = arr[i]; if (v !== undefined) { ... }`.
4. **Pure Deterministic Core:** Zero `any`, zero `eval`, zero `Math.random()`, zero `Date.now()`, zero `Map`/`Set`, zero `BigInt`, zero template-string side effects. Use `Math.floor(...)` for integer division and explicit modulo wrap.
5. **Exact Entrypoint:** Standalone `.uni.ts` kernel oracle programs export `export function main(n: number): number` (or typed pure functions for library packs).
6. **Formal `OM 0.1` Exact Syntax:** Header `om 0.1`, `model <name>` (optional `depth <N>`), `type Perm = ordered { ... }`, `var x: lo..hi = init`, `action <name> when <lhs> == <rhs> and <c2> then x := v1, y := v2` (NOTE: equality is `==` and inequality is `!=`, NEVER single `=`!), `claim <name> always (<inv>)` (non-vacuous), and optional inline `twin broken_<name> { ... } expects refute <claim>`. Zero U+2014 em dashes anywhere.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.

## Kernel Determinism & Error Discipline
- Enforce strict `fail-closed` refusal on invalid capabilities or inputs (returning typed `Err(` / `EINVAL` codes) and verify `byte-identical` deterministic execution across targets.
