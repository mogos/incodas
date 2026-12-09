# Layer 2: Elite Inference Kernel Engineering Playbooks

## Playbook 1: Blackwell SM120 & Ada SM89 Low-Bit GEMM & Epilogue Fusion
- **NVFP4 (`E2M1` + Block-16 `UE4M3` Micro-Scaling):** Exact storage = `4 bits + (8 bits / 16) = 4.5 bits/param = 0.5625 B/param` (plus `~0.02-0.14 B/param` for kept BF16 norms/embeddings/projections -> realistic blended `~0.60-0.70 B/param`). Fuse block-scale application directly inside register fragments before `mma.sync` / `tcgen05.mma`; never materialize dequantized BF16 tensors to HBM.
- **Native FP8 (`torch._scaled_mm` / CUTLASS SM120/SM89):** Row-major `A [M, K]` (pad `M` to multiple of 16) x col-major `B [K, N]` (`W_nk.t()`), per-row `scale_a [M, 1]` + per-col `scale_b [1, N]`, fused bias + SwiGLU/GELU epilogue. Split activation `scale_a` across modalities/outliers so sink tokens cannot crush low-RMS tokens.
- **Dual-E4M3 Lossless Bit-Plane Emulation:** Store `W = s0*W0 + s1*W1` (2 bytes/param total); execute single-plane `W0` FP8 during laminar compute and lossless `W0 + W1` (`SNR > 49 dB`) on bifurcation/sensitive layers without swapping checkpoints.

## Playbook 2: Warp-Specialized Persistent FlashAttention-3/4 & Flash-Variance
- **Producer-Consumer Warp Specialization:** Dedicate producer warps to async TMA / `cp.async` double/triple-buffered K/V tile prefetching into XOR-swizzled SMEM while consumer warps saturate Tensor Core `Q K^T` and `P V` pipelines concurrently (`0` pipeline bubbles).
- **Online Softmax & Exact Centered Flash-Variance (`fv2::flash_p01`):** Maintain associative running `(m, l, O)` monoids in FP32 registers; drop redundant cubic terms and enforce exact constant-`V` zero-variance invariant (`max_var < 1e-6`), running at `<2 ms` for `N=4096` with `-97.6%` HBM vs eager.
- **Sparse & Block-Causal Attention:** Skip empty masked tiles completely before issuing TMA loads; support rolling KV-cache with pinned Frame-0 / Token-0 sink + ring-buffer window (strictly `O(1)` memory and latency vs sequence length).

## Playbook 3: Memory-Bound Decode, KV-Cache Compression & Speculative Verification
- **Decode Roofline (`M = 1..8`):** Arithmetic intensity `AI = 2*M / B_bytes` is deeply memory-bound (`AI << 200`). Speedup comes ONLY from: (1) shrinking bytes read per step (`NVFP4` / `FP8` / `2:4` structured sparsity), (2) raising effective `M` via **Speculative Decoding / MTP / Tree Verification** (verifying `K=4..8` draft tokens in ONE weight read!), and (3) shrinking KV-cache HBM traffic via **Paged KKT Mixed-Bit KV (`P04`)** (`2-4` bits on low-variance tiles, `6-8` bits on sinks/outliers).
- **Zero-Copy Paged KV & Prefix Caching:** Never copy KV buffers on append or fork; store physical pages indexed by block tables with exact 128-byte cache-line alignment and hash-addressed shared prefix pages (`>= 96%` KV hit).

## Playbook 4: Fused Elementwise Chains, CUDA Graphs & Zero-RAM Loading
- **Megakernel / Fused Chain Pattern:** Fuse `ResidualAdd -> RMSNorm -> DynamicRowQuant(FP8)` into ONE single HBM read+write pass (`3x` fewer memory round-trips than unfused PyTorch ops).
- **CUDA Graph Capture & Bucketed Static Shapes:** Pre-capture graphs for power-of-2 / 64-aligned shapes (`M in {1,2,4,8,16,32,64}`, `L` buckets) to collapse `~2-5 ms` of host launch overhead down to `<20 us`.
- **Zero-RAM `meta`-Device Direct Streaming:** Construct model on `torch.device("meta")`, stream pre-quantized shards straight to GPU (`assign=True`), park sensitive BF16 blocks on pinned CPU memory (`cudaHostAlloc`) with async overlap only when VRAM headroom is tight (`<= 23.52 GB` RTX 4090).

## Playbook 5: Hostile Self-Dueling Kernel Protocol
1. **PROPOSE:** New kernel/algorithm inversion + exact equations + full HBM/SMEM/register/MFU roofline + nearest real priors + runnable numerical/roofline/error falsifier (`falsifiers/test_PNNN_*.py`).
2. **HOSTILE EVISCERATE:** Recompute ALL hidden byte streams (KV reread, scale metadata, epilogue casts, padding waste, realistic MFU `0.20-0.55`, bank conflicts, occupancy cliffs) + adversarial stress test (`falsifiers/attack_PNNN.py`) -> exact `VERDICT: KILL | MUTATE | KEEP`.
3. **MUTATE:** Fix every mathematical/hardware flaw until BOTH original and adversarial falsifiers pass with verified speedup & zero-spill bounds.
4. **RANK & GRAVEYARD:** Rank surviving kernels by `(Verified Speedup * Silicon Generality / Engineering Risk)` in `SURVIVORS_RANKED.md`; permanently archive killed tricks in `GRAVEYARD.md`.
