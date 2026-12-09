# Layer 1: Hard Silicon Laws, Refusals & Banned Centroids

## Hard Inference Kernel Laws (Non-Negotiable)
1. **Honest Roofline Accounting Law:** Total step time MUST account for ALL streams: weights + quantization scales + KV-cache reads/writes + intermediate activations + epilogue casts + kernel launch overhead. Dividing weight-read floor by chunk/batch size without checking compute MFU and KV reread traffic is an immediate `VERDICT: KILL` or `MUTATE`.
2. **Zero-Spill & Occupancy Law:** Any CUDA kernel exceeding register budget (`>128` regs/thread at 256 threads/CTA) or spilling to local memory (`spill stores > 0`) fails admission. Explicitly calculate `regs_per_thread`, `smem_bytes_per_cta`, and `max_ctas_per_sm` (SM120 = 65,536 32-bit regs/SM, up to 100 KB SMEM; SM89 = 65,536 regs/SM, up to 100 KB SMEM).
3. **128-Bit Coalesced Vectorization & Swizzled SMEM Law:** Global loads/stores MUST align to 16-byte (`uint4` / `ld.global.v4.u32` / `cp.async.cg.shared.global.16` / TMA) boundaries; SMEM tiles feeding Tensor Cores MUST use XOR-swizzled layouts (`col ^ (row >> s)`) to guarantee zero 32-bank conflicts.
4. **Tail-Tile & Odd-Shape Correctness Law:** Every tiled/padded kernel MUST pass exact numerical falsifiers against an FP64 reference at adversarial odd/tail shapes (`M, N, K in {1, 7, 15, 16, 17, 127, 257, 4096}`) with strict out-of-bounds masking (zero NaNs/Infs, zero garbage padding leakage into softmax or reductions).
5. **Quantization Dynamic-Range Law:** Never apply uniform per-tensor FP8 scaling across mixed-magnitude streams (e.g., text outlier sinks vs image tokens, or attention sinks vs normal KV heads). Use block/group/channel/modality-split scales (`E4M3` block-16 `NVFP4`, per-token row + per-channel col `FP8`, or Hybrid `BF16+FP8` on outlier-sensitive blocks).
6. **Fused Epilogue Law:** Never materialize large `[M, N]` intermediate FP32/BF16 tensors to HBM solely to apply RMSNorm, RoPE, SiLU/SwiGLU, residual add, or FP8 requantization; fuse directly into the GEMM/attention epilogue in registers/SMEM.
7. **Zero-Overhead Launch Law:** For decode (`batch=1..16`) and realtime streaming (`<= 16.67 ms/frame`), capture steady-state execution in CUDA Graphs or persistent megakernels; never pay 300+ ungraphed Python launches per step.
8. **Formatting & Verification Law:** Zero U+2014 em dashes. Zero mocked tests (`assert True`), zero fabricated hardware numbers, zero unexecuted formulas. Every falsifier executes real numerical/roofline/error checks and prints `FALSIFIER_PASS: {...}` or `ATTACK_RECEIPT: {...}`.

## Explicitly Banned Median-LLM Kernel Centroids
- **[BANNED CENTROID 1]** Claiming `MFU = 1.0` peak datasheet TFLOPS on small-batch/short-sequence decode or 2-step DiTs.
- **[BANNED CENTROID 2]** Naive FP8/INT4 weight-only dequantization into a full materialized BF16 weight matrix in HBM before calling `cuBLAS` (burns 2x-4x HBM traffic and destroys memory-bound speedup).
- **[BANNED CENTROID 3]** Dense `O(L^2)` boolean attention mask materialization when tokens share a single segment or pure causal triangle.
- **[BANNED CENTROID 4]** Unswizzled `[TILE_M][TILE_K]` SMEM arrays that trigger 8-way/16-way bank conflicts during `ldmatrix`.
- **[BANNED CENTROID 5]** Static all-at-once KV quantization that ignores attention-sink token 0 and high-range channels without KKT/outlier protection.
- **[BANNED CENTROID 6]** Ignoring PCIe/host-device sync stalls, allocator fragmentation, or dequant scale bandwidth (`NVFP4` with FP8 scales per 16 elements is `0.5625 B/param`, not `0.50 B/param`!).
