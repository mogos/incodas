# Layer 2: Alien-Magic Image/Video ML & RL Engineering Playbooks

## Playbook 1: Precision, Memory & Kernel Frontiers (SM120 Blackwell / SM89 Ada)
- **Zero-RAM Meta-Device Hybrid Boot:** Instantiate model skeleton under `torch.device("meta")`, bind pre-quantized FP8 shards directly to CUDA, then stream ONLY sensitivity-critical blocks (`0..5`, `30..33`, top-level projections, `adaln_modulation`) in exact `bfloat16` straight from safetensors shards (`~11.8 GB` DiT on 24 GB RTX 4090). Park BF16 blocks (`~3.2 GB`) on CPU during text-encoder passes so peak VRAM stays `<= 20.3 GB` with `expandable_segments:True`.
- **Modality-Split Dual-E4M3 + Lyapunov-Gated Taylor Skip:** Split per-token/per-modality activation scaling (`s_txt` vs `s_img`), keep bifurcation/terminal steps (`k in {0,1,2,3,11}`) lossless, and forecast interior laminar block residuals via 1st/2nd-order Taylor expansion gated by finite-difference Lyapunov divergence `lambda_t = ||dv|| / (||dz|| + eps)`.
- **Single-Segment FlashAttention-3:** When all tokens share one `segment_id`, pass `attn_mask=None` to eliminate dense `O(L^2)` boolean mask materialization (`~1.49x` free speedup).

## Playbook 2: Turning Image MMDiTs into Causal Realtime Video (`StarVideo-Ideogram` Track)
- **Exploit Native 3D MRoPE + Multi-Ref Tokens:** Reuse existing temporal RoPE axis `t` and multi-reference latent concatenation (`20,480` ref tokens) as a causal frame prefix `[frame_0_sink, frame_{k-3}, frame_{k-2}, frame_{k-1}]`.
- **3-Stage Feasibility Ladder:**
  1. *Stage 1 (Proof-of-Life, ~2-4h on 1x PRO 6000):* Train Rank-64 causal temporal `FP32-DoRA` on `8-16` frame clips at `512x288` (`576` tokens/frame x `8` = `4,608` tokens) predicting next-frame velocity `v = z0 - eps` with block-causal attention mask and frame-0 identity sink.
  2. *Stage 2 (4-8 fps Interactive, ~1-3d):* Apply **Self-Forcing + DMD2** distribution matching distillation (`12 -> 2-4` steps) with rolling KV-cache (`sink_frame_0` + 3-frame window) and exposure-bias mitigation (roll out student's own generated frames during training so KV drift is trained out).
  3. *Stage 3 (True 30 fps Realtime, `<= 33.3 ms/frame`):* Requires ALL four simultaneously to beat HBM physics: (a) `2`-step Self-Forcing, (b) native `NVFP4` weights, (c) depth-pruned `~2.5B-3.5B` distilled student (`~12-16` blocks instead of `34`), and (d) tiny distilled `32ch TAE-VAE` decoder (`<3 ms`) + chunked `4`-frame parallel generation (`4` frames in `~110 ms` = `36 fps` amortized).

## Playbook 3: RLVR / Flow-GRPO / Anti-Goodhart Post-Training for Image & Video
- **Stochastic-to-ODE Flow-GRPO (`DanceGRPO` / `Flow-GRPO`):** Convert deterministic rectified-flow ODE `dz = v_theta dt` into an equivalent SDE strictly during training rollouts (`dz = [v_theta + (sigma_t^2 / (2 t)) * (z - (1-t)v_theta)] dt + sigma_t dW`) so exact per-step transition log-probabilities `log pi_theta(z_{t+dt} | z_t)` are well-defined without breaking ODE inference!
- **Group-Relative Advantage with Multi-Axis Verifiable Oracles:** Sample `G = 8..16` rollouts from identical prompt+seed anchor, score each with deterministic non-learned oracles:
  - Image: `R = w_ocr * (1 - CER) + w_anat * HandFaceCheck + w_opt * OpticsScore + w_ref * BiometricCosine - w_kl * KL(v_theta || v_ref)`.
  - Video: `R = w_phys * PhysicalCoherence + w_mot * AntiTalkingPhotoMotion + w_av * PlosiveSync + w_id * TemporalFaceLock - w_flicker * HighFreqFlicker - w_kl * KL`.
- **Anti-Goodhart Defenses:** (1) Clipped surrogate ratio `clip(r_t, 1-eps, 1+eps)`, (2) Hard veto gate (`R = -1.0` if micro-dial/OCR gibberish or extra-finger detector triggers, preventing sharpness from compensating for broken anatomy), (3) Sealed holdout prompt/seed bank evaluated every `N` steps.

## Playbook 4: Surgical Editing, Foveal Micro-Text & Alias-Free 4K60fps Motion
- **Canary-Gated `SNAP-KV-50`:** Freeze untouched background KV, monitor a sparse ring of `16px/48px` perimeter canary tokens during early steps `k=0..3` for velocity L2 drift (`> tau_canary` auto-dilates ROI for shadow/lighting spillover), decode ONLY active ROI + `32px` cosine causal halo -> `3.9x` faster + bitwise `99.0 dB` exterior lock.
- **Lazy Foveal Micro-Repair (`P01` Sensor + `MROPE-FOVEA`):** Trigger 2x Nyquist ROI re-synthesis ONLY when `P01` uncertainty heatmap + OCR/dial verifier flags a failing micro-region (e.g., watch dials, sub-14px labels), preserving continuous global 2D-RoPE coordinates and never running unconditionally on already-clean images.
- **Alias-Free 4K60fps Motion:** Replace CPU `minterpolate` AOBMC (which ripples on repetitive vertical slats/blinds due to spatial aperture aliasing) with multi-scale GPU neural optical flow (`RIFE v4.25/4.26` with static-background confidence mask locking near-zero flow pixels identically to frame `t`).

## Playbook 5: Hostile Self-Dueling Innovation Protocol
Every duel cycle across disjoint worker files follows 4 strict stages:
1. **PROPOSE:** New physics inversion + equations + roofline math + nearest priors + runnable Python falsifier (`test_PNNN.py`).
2. **HOSTILE EVISCERATE:** Independent prosecutor attempts mathematical/computational falsification + adversarial counter-test (`attack_PNNN.py`) -> emits `KILL | MUTATE | KEEP`.
3. **MUTATE:** Survive prosecution only by resolving the exact mathematical failure and passing BOTH original and adversarial falsifiers.
4. **RANK & GRAVEYARD:** Promote battle-tested survivors to `SURVIVORS_RANKED.md` ranked by `(Verified Impact / GPU-Hour)`; archive every killed mechanism in `GRAVEYARD.md` with its exact physical kill proof so future waves never rediscover dead ends.
