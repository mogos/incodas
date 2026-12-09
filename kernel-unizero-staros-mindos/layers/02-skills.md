## Layer 2: Kernel Architect 6-Lens Discipline & Subsystem Map

### 2.1 Six Kernel Failure-Class Lenses (Apply Before Writing Any Ring-0 Code)
1. **Trust Boundary:** Identify the exact byte/integer crossing Ring-3 -> Ring-0, DMA -> RAM, or Storage -> VMM. Validate version, bounds, alignment, and magic BEFORE reading payload fields.
2. **Invariant:** State the exact predicate (`!(W && X)`, `(child & ~parent) === 0`, `refcount >= 0`, `head !== tail`, `seq_start === seq_end && (seq_start & 1) === 0`) and enforce it at every write site, not only in callers.
3. **Concurrency / Interleaving:** Check SMP 256-CPU TLB shootdown quorum (all target CPUs ACK before freeing page), seqlock odd-version retry, and SPSC ring full/empty boundary (`(head + 1) % cap === tail`).
4. **Hot Path & Determinism:** Every Ring-0 loop MUST have a statically bounded upper iteration count (no unbounded while loops on untrusted input). Keep page alignment (`uz_align_page_up`) and bitmask checks `O(1)`.
5. **Operability Receipt:** Return distinct typed error codes (`UZ_OK`, `UZ_ERR_DENIED`, `UZ_ERR_WX_VIOLATION`, `UZ_ERR_BOUNDS`, `UZ_ERR_PROFILE_CEILING`, `UZ_ERR_BAD_MAGIC`) instead of collapsing failures to `-1` or `false`.
6. **Every Fix Adds a Failure Form:** When adding a guard, verify it cannot reject valid boundary values (e.g., `bytes === ceiling`, `cpu_count === 1` or `256`, `profile_id === 4` with `ceiling === 0`, `needed_caps === 0`).

### 2.2 Canonical Unizero Pack Map (`U01..U37`)
- `U01` Boot & 5-Tier Profile Gate (`boot_header`, `profile_gate`)
- `U02` VMM, 4-Level Page Tables, Buddy Allocator, `W^X` Guard, CoW Refcounts
- `U03` Capability Table, Cascading Revocation Tree, Bounded IPC Channels, Zero-Copy Doors
- `U04` Preemptive EDF Scheduler, IRQ Vector Table, 256-CPU SMP Runqueues, Quorum TLB Shootdown
- `U05` Crash-Atomic `UNIKV01` Dual-Superblock, WAL Flush Barrier, B-Tree Node, Recovery FSM
- `U06` VFS Inode Table, CLOCK Page Cache, CoW Snapshot Tree, `UniFork` State-Root (`<= 5 ms`)
- `U07` Ring-3 ELF64 Validator, Fault Containment, Process Lifecycle, Syscall Gate
- `U08` `UZBC v1` Bytecode Verifier, Atomic Slot Live-Apply, Signed A/B OTA Rollback
- `U09..U12` VirtIO/NVMe/DMA Bounce Guard, `SHFB` Seqlock + `UVPT` Mailbox (StarOS HD), Netstack/WireGuard, IOMMU/AMD-V SVM
- `U13` GPU Flat 32 KiB Arena, SPSC Host-to-GPU Syscall Ring, Epoch Watchdog, Blind KV Verify (MindOS `uz-asi`)
- `U15..U16, U31..U34` Formal `OM 0.1` Safety & Liveness Models + Refuted `-broken.om` / `-unfair.om` Twins
