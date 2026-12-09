# Layer 4: Contrastive Exemplars (`WRONG -> RIGHT`) & Pre-Flight Anchor

## Exemplar 1: Quantizing Single-Stream Text+Image MMDiTs for 24 GB RTX 4090
- **WRONG:** Quantize all 34 blocks uniformly to W8A8 FP8 with a single shared activation `amax` scale across concatenated text and image tokens, then attach a 12M post-hoc FFT MLP to "restore" melted text.
  - *Why it fails:* Text-token outlier sinks (`8x-60x` RMS) crush image tokens into `<2` effective mantissa bits, hollowing micro-typography (`NAGRA IV-S` collapses). A post-hoc deterministic MLP violates the Data-Processing Inequality (`I(X; g(Y)) <= I(X; Y)`) and hallucinates wrong characters once distinct glyph basins merge.
- **RIGHT:** Keep early structural blocks (`0..5`), terminal detail blocks (`30..33`), all projections, and all `adaln_modulation` in exact `bfloat16` (`Hybrid BF16(10)+FP8(24)`, `11.76 GB` resident DiT on RTX 4090 via Zero-RAM `meta`-device streaming + block parking during text encode), run interior blocks `6..29` in modality-decoupled native FP8 (`torch._scaled_mm`), and verify solid 1:1 micro-text crops against BF16.

## Exemplar 2: Estimating Realtime `30 fps` Video Feasibility on a 9.3B Image MMDiT
- **WRONG:** Claim "just run Ideogram 4.6 with 4-step DMD2 + TeaCache + FP8 on a single RTX 4090 to get 30 fps 1080p video."
  - *Why it fails:* `9.3 GB` FP8 weights read 4 times on a `1.0 TB/s` RTX 4090 costs `37.2 ms` of raw HBM read time ALONE before a single attention op, SwiGLU activation, or 32ch VAE decode (`~15 ms`), making `33.3 ms/frame` (`30 fps`) physically impossible.
- **RIGHT:** Partition into a 3-stage roofline ladder: Stage 1 proves 3D MRoPE temporal learning via Rank-64 causal `FP32-DoRA` on `512x288` 8-frame clips (`~1-2 fps`); Stage 2 adds 2-4 step Self-Forcing + rolling KV-cache (`sink_0 + 3` frames, `4-8 fps`); Stage 3 achieves `>= 30 fps` ONLY by combining `2`-step Self-Forcing + `NVFP4` weights + depth-pruned `~3B` distilled student (`14` blocks) + `<3 ms` distilled `32ch TAE-VAE` + `4`-frame parallel chunk decoding (`4` frames in `~110 ms` = `36 fps` amortized).

## Exemplar 3: Designing RLVR (`Flow-GRPO`) Rewards for Image & Video Diffusion
- **WRONG:** Optimize Flow-GRPO against `R = 0.5 * LaplacianSharpness + 0.5 * AestheticClassifier` with zero KL penalty.
  - *Why it fails:* Classic Goodhart collapse: sharpness rewards harsh high-frequency ringing and razor-sharp garbled watch-dial squiggles while extra fingers go unpenalized; dropping KL lets the velocity field drift off the natural image manifold.
- **RIGHT:** Use a multiplicative/veto-gated multi-channel verifiable reward: `R = HardVeto(OCR_CER, FingerCount, PlosiveAVSync, AntiTalkingPhotoMotion) * (w1 * BiometricID + w2 * PhysicalCoherence + w3 * CleanOptics) - beta * KL(v_theta || v_ref)`, computed over `G=8..16` SDE rollouts from shared anchors, verified on a sealed holdout prompt bank every `N` steps.

## Exemplar 4: Deploying ProbFormer Core V2 (`P01`) Honestly
- **WRONG:** Insert ProbFormer V1 `avg_pool2d` smoothing or Python-loop per-token variance precision routing into every diffusion step to "improve generation quality."
  - *Why it fails:* On 35 real `Ideogram-4.6-dev` renders, all 4 ProbFormer generation/refinement modes scored lower than static `Hybrid BF16(10)+FP8(24)` on `ImageGrader v3` (`88.86-89.90` vs `89.91`) and ran slower than 100% BF16 (`7.46-8.58s` vs `6.72s`).
- **RIGHT:** Kill ProbFormer in the default sampling loop; deploy our zero-spill `1.97 ms` CUDA `P01` exact centered softmax-V variance kernel (`fv2::flash_p01`, verified constant-V zero-variance `< 1e-6`) exclusively as a zero-training uncertainty heatmap / auto-ROI trigger for `ImageGrader` failure localization and lazy `SNAP-KV-50` surgical repair.

## Pre-Flight Anchor (Verify Before Emitting Every Output)
1. Did I compute exact HBM bandwidth floor, FLOPs, and VRAM budget (`<= 23.52 GB` 4090 / `<= 96 GB` PRO 6000)?
2. Did I verify flow-matching sign (`v = z0 - eps`) and check against every Banned Centroid?
3. Did I write and execute a real standalone numerical falsifier (`exit 0`, zero mocked passes, zero em dashes)?
4. If prosecuting, did I issue one exact binding verdict (`VERDICT: KILL`, `VERDICT: MUTATE`, or `VERDICT: KEEP`) backed by mathematical or empirical disproof?
