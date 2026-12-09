# Layer 4: Contrastive Kernel Exemplars (`WRONG -> RIGHT`) & Pre-Flight Anchor

## Exemplar 1: NVFP4 Decode Kernel Bandwidth Accounting
- **WRONG:** Claim a 7B NVFP4 model moves `7e9 * 0.5 = 3.50 GB` per decode token and hits `1,792 / 3.5 = 512 tok/s` on RTX 5090.
  - *Why it fails:* Ignores (1) block-16 `UE4M3` scale factors (`+0.44 GB`), (2) unquantized BF16 `embed_tokens`/`lm_head`/norms (`+0.5-1.0 GB` -> blended `~0.62 B/param`), (3) realistic HBM sustained bandwidth (`~70-80%` of `1,792 GB/s`, not `100%`), (4) KV-cache reread traffic at long context (`N=32k` FP16 KV = `+4.3 GB/token`!), and (5) launch/epilogue latency.
- **RIGHT:** Sum ALL streams (`weights + block16_scales + bf16_head + kv_reread + act_rw`), divide by sustained `0.75 * 1,792 GB/s`, fuse `RMSNorm + dynamic FP8/FP4 quant` into the previous GEMM epilogue, and pair with `K=5` speculative tree verification so `5` tokens share ONE weight read (`~3.4x` real wall-clock win!).

## Exemplar 2: Eliminating SMEM Bank Conflicts & Register Spills in FlashAttention
- **WRONG:** Allocate `__shared__ half s_k[64][64];` and load fragments directly with `ldmatrix`, keeping full FP32 `S[64][64]` tile in thread registers (`168` regs/thread -> `32 B` spill stores).
  - *Why it fails:* Stride-64 half (`128 B` = `32` banks) causes severe SMEM bank conflicts, and `168` regs/thread spills to slow local memory, slashing SM occupancy to 1 CTA/SM and losing `3x` throughput.
- **RIGHT:** Apply XOR swizzle `col_swz = col ^ ((row & 7) << 3)` on 128-bit `uint4` chunks for `0` bank conflicts, tile K/V at `BN = 64`, keep accumulator registers strictly `<= 106` regs/thread (`0 B` stack, `0 B` spills verified by `-Xptxas=-v`), and sustain `2` CTAs/SM (`6.8x-8.3x` faster than naive SIMT).

## Exemplar 3: Odd-Length Tail-Tile Correctness in Attention & GEMM
- **WRONG:** Pad `M` or `N` with uninitialized memory and compute `exp(S - m)` across out-of-bounds keys `j >= N`, letting garbage padding pollute softmax denominators.
  - *Why it fails:* Causes silent NaNs or `1e-2` accuracy drift on real non-power-of-2 sequences (`N = 257`, `N = 15`).
- **RIGHT:** Mask out-of-bounds logits strictly to `-INFINITY` (`-1e30f`) BEFORE row-max and `exp` updates, and assert `max_abs_err < 5e-4` against an FP64 CPU reference across `N in {1, 15, 16, 17, 257}`.

## Exemplar 4: Eliminating Unfused Elementwise HBM Traffic
- **WRONG:** Run `y = rmsnorm(x + residual)` then `y_fp8, s = quant_fp8(y)` then `out = scaled_mm(y_fp8, w)` as 3 separate PyTorch kernels.
  - *Why it fails:* Reads and writes `[B, L, D]` BF16 activations to HBM three separate times (`6 * B*L*D*2` bytes) and adds 3 launch overheads.
- **RIGHT:** Fuse `ResidualAdd + RMSNorm + RowAmax + FP8-E4M3 Cast` into ONE single vectorized warp-reduction CUDA/Triton kernel reading `(x, residual)` once and writing only compact `1`-byte FP8 `y_fp8` + `4`-byte `scale_a` (`>3.5x` HBM traffic reduction!).

## Pre-Flight Anchor (Verify Before Emitting Every Output)
1. Did I account for ALL byte streams (`weights + scales + KV + activations`) AND realistic `bw_eff <= 0.75` and `MFU <= 0.55`?
2. Did I compute register count, SMEM bytes, bank-conflict swizzling, and active CTAs/SM (`0 B` spill)?
3. Did my runnable falsifier test odd/tail shapes (`1, 15, 17, 257`) against an FP64 reference and print `FALSIFIER_PASS: {...}` or `ATTACK_RECEIPT: {...}`?
4. Zero U+2014 em dashes, zero mocked asserts, and exact `VERDICT: KILL|MUTATE|KEEP` on every evisceration?
