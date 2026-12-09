# Contrastive Many-Shot Exemplars (Wrong Centroid Slop vs Canonical Innovation Pack)

## WRONG (Instant Rejection: Centroid Gravity + Metaphor Without Math + Zero Kill)
```json
{
  "ideas": [
    {
      "name": "Quantum-Inspired Adaptive Speculative Decoding",
      "description": "Use a bigger drafter model with better INT4 quantization and dynamic tree width to get 15% faster inference seamlessly."
    }
  ],
  "review": "All ideas look revolutionary and ready to ship!"
}
```
Why this fails EVERY gate:
- Proposes pure consensus centroids ("bigger drafter", "INT4 quantization", "+15% incremental tuning").
- Uses empty metaphor ("Quantum-Inspired") with zero bandwidth/FLOPs equation.
- Missing `banned_centroids`, `inverted_assumptions`, `3` real `nearest_priors`, `48h` binary falsifier, hostile `KILL`/`MUTATE` verdicts, `anti_mirage_trust_gate`, and `uncertainty`.

## RIGHT (Canonical Frontier Innovation Pack Passing `structured_spec_oracle`)
```json
{
  "domain_and_instruments": {
    "domain": "Deterministic Single-GPU Speculative Decoding for Structured Code Generation",
    "measured_sota_baseline": "EAGLE-3 draft-verify achieves 4.1x mean speedup on 8B BF16 code tasks at 1.0 TB/s HBM3 bandwidth",
    "hardware_roofline": "RTX 5090 32 GB GDDR7 at 1.79 TB/s memory bandwidth, 209.5 FP16 TFLOPS; decode is strictly memory-bandwidth bound at arithmetic intensity I < 117 FLOP/B",
    "unique_instruments": "Compiler-backed incremental AST/DFA parser (sub-20us per token) + deterministic four-target verifier + full token-level KV trace vault"
  },
  "banned_centroids": [
    "Train a larger neural drafter head or deeper EAGLE-style autoregressive predictor",
    "Apply uniform INT4/FP4 weight quantization with standard KV-cache compression",
    "Tune static speculative tree fan-out or acceptance temperature thresholds",
    "Distill a smaller standalone dense student model on synthetic code traces",
    "Combine Medusa multi-head decoding with generic prompt-lookup n-gram caching"
  ],
  "inverted_assumptions": [
    {
      "dimension": "mimetics",
      "hidden_assumption": "Drafting must be performed by a neural forward pass over hidden states",
      "inversion": "Zero-FLOP deterministic compiler-grammar + AST symbol-table transducers emit exact multi-token syntactic spines for free between neural semantic branch points"
    },
    {
      "dimension": "incentives",
      "hidden_assumption": "Evaluate drafters by mean accepted length on unconstrained prose benchmarks",
      "inversion": "Optimize accepted bytes per HBM byte read on strictly typed code where compiler invariants collapse branching factor from 50,000 tokens to 1-4 valid continuations"
    },
    {
      "dimension": "entropy",
      "hidden_assumption": "Every token position requires full target-model vocabulary softmax and KV write",
      "inversion": "Forced-token spans with grammar entropy H = 0 skip neural drafting completely and batch-verify as one prefill slice at high arithmetic intensity"
    },
    {
      "dimension": "recursion",
      "hidden_assumption": "Grammar constraints are static regexes divorced from the repository's live type environment",
      "inversion": "Maintain an incremental type-checked symbol automaton per active file so every accepted token prunes downstream candidate space recursively"
    },
    {
      "dimension": "tail_risk",
      "hidden_assumption": "Speculative rejection only wastes compute without altering output distribution",
      "inversion": "Enforce exact rejection-sampling distribution invariance with bit-level seed replay so accelerated decoding matches unaccelerated greedy/nucleus reference 100%"
    }
  ],
  "breakthrough_directions": [
    {
      "id": "D1",
      "name": "Zero-Entropy Compiler Spine Speculation (ZECSS)",
      "one_sentence_axiom": "Eliminate neural drafting on compiler-forced tokens by fusing an incremental LR(1)/type automaton directly into the target verifier's single batched prefill pass.",
      "pattern_inversion": "Inverts the entropy assumption that every token needs neural prediction; shifts deterministic syntax/type spans from memory-bound decode (I ~ 2) to compute-bound verification (I >= 64).",
      "mechanism_equation": "Let p_f be fraction of tokens with incremental type-automaton branching |V_t| == 1 (empirically 0.42-0.58 on typed TS/Rust). Effective tokens per HBM weight read W rises from 1 to E[k] = 1 / (1 - p_f) * E[k_neural], raising arithmetic intensity I = (2 * E[k] * P) / (2 * P) = E[k] flops/byte with zero extra drafter weight bytes W_draft = 0 and CPU automaton latency t_dfa < 15us << t_hbm (~4ms).",
      "change_of_kind_vs_degree": "Replaces learned approximate neural drafting with an exact zero-weight algebraic symbol transducer; rivals without an incremental compiler-type automaton cannot express |V_t| == 1 lookahead.",
      "nearest_priors": [
        {
          "work": "Outlines / XGrammar CFG Constrained Decoding (Dong et al.)",
          "mechanism": "Computes per-token bitmasks from a context-free grammar to mask invalid logits during standard decoding.",
          "exact_differentiator": "Masks logits one step at a time without multi-token forced-span lookahead or semantic type-environment pruning; ZECSS speculates multi-token forced spines across type scopes in a single target verify pass."
        },
        {
          "work": "EAGLE-2 / EAGLE-3 Speculative Decoding (Li et al.)",
          "mechanism": "Lightweight autoregressive neural draft head predicting feature vectors + tokens for tree verification.",
          "exact_differentiator": "Spends GPU memory bandwidth and trainable parameters guessing syntax that the compiler already knows deterministically; ZECSS uses zero neural draft weights on forced spans."
        },
        {
          "work": "Prompt Lookup Decoding (Saxena)",
          "mechanism": "Copies matching n-grams from the input prompt as speculative drafts.",
          "exact_differentiator": "Blind surface string matching with zero type/scope semantics; ZECSS derives exact valid identifiers and type annotations from the compiler symbol table even when never verbatim in prompt."
        }
      ],
      "moat_tier": "B-Hard",
      "spike_48h_falsifier": {
        "experiment": "Instrument incremental parser + type-scope automaton on 50 real typed Starscript/Rust edit trajectories on 1x RTX 5090, measuring forced-span length distribution and end-to-end exact-match tok/s vs baseline vLLM/StarInfer decode.",
        "hardware": "1x RTX 5090 32 GB GDDR7 + 16-core CPU host",
        "binary_promote_threshold": ">= 1.65x net wall-clock tok/s speedup over unaccelerated decode AND 100.0% exact token-distribution equivalence on differential oracle AND CPU automaton overhead < 3% of step time",
        "binary_kill_threshold": "< 1.30x net speedup OR automaton stalls > 15% of GPU step time OR any distribution drift vs reference verifier"
      },
      "honesty_ledger": {
        "confidence_0_1": 0.72,
        "strongest_failure_argument": "BPE subword tokenizers split syntax and identifiers across arbitrary boundaries so |V_t| == 1 spans may fragment across token merges unless the automaton operates directly on the BPE trie.",
        "blind_spot": "Unstructured comments and free-form docstrings have high entropy where ZECSS yields zero gain and must compose cleanly with a semantic drafter."
      }
    },
    {
      "id": "D2",
      "name": "Static-CFG BPE-Trie Co-Compiled Verification Kernels",
      "one_sentence_axiom": "Pre-compile the target language's BPE-aligned prefix trie into a flat GPU-resident CSR automaton so batched tree verification prunes invalid branches inside L2 cache with zero host-device sync.",
      "pattern_inversion": "Inverts the PCIe host-sync entropy bottleneck where CPU mask generation stalls GPU verification kernels every decode step.",
      "mechanism_equation": "Store BPE-aligned grammar transitions as a compressed sparse row table of size <= 16 MB fitting wholly in RTX 5090 96 MB L2 cache; per-step GPU warp mask lookup takes O(1) L2 reads (~40ns) vs PCIe host-device sync (~18us), cutting mask latency by >400x.",
      "change_of_kind_vs_degree": "Eliminates the CPU-GPU synchronization barrier by co-compiling tokenizer + grammar into a single GPU-resident state machine.",
      "nearest_priors": [
        {
          "work": "LLGuidance (Microsoft)",
          "mechanism": "Fast Rust CPU Earley parser generating token masks overlapped with GPU execution.",
          "exact_differentiator": "Still executes on host CPU and transfers bitmasks across PCIe; D2 removes host-device mask transfer entirely by compiling transitions into GPU L2 CSR tables."
        },
        {
          "work": "XGrammar Bitmask Caching",
          "mechanism": "Splits context-independent and context-dependent token masks on CPU with async copy.",
          "exact_differentiator": "Cannot handle dynamic speculative tree branches inside one fused GPU verification kernel without host round-trips."
        },
        {
          "work": "CUDA Finite Automata (cuDF / RAPIDS string engines)",
          "mechanism": "Parallel GPU DFA traversal over byte streams for ETL filtering.",
          "exact_differentiator": "Operates on raw bytes for offline regex matching rather than live BPE-token speculative tree pruning fused with attention logits."
        }
      ],
      "moat_tier": "B-Hard",
      "spike_48h_falsifier": {
        "experiment": "Compile JSON+TypeScript subset BPE-trie CSR (< 16 MB) into a standalone Triton/CUDA mask kernel and benchmark step latency vs CPU XGrammar mask transfer across batch sizes 1..64.",
        "hardware": "1x RTX 5090 32 GB GDDR7",
        "binary_promote_threshold": "CSR table <= 16 MB AND fused GPU mask latency < 25us at batch=32 (>= 8x faster than CPU+PCIe baseline) with 0 mask mismatches vs reference parser",
        "binary_kill_threshold": "CSR table explodes > 64 MB on realistic BPE vocabularies OR fused kernel < 2x faster than overlapped CPU async masking"
      },
      "honesty_ledger": {
        "confidence_0_1": 0.64,
        "strongest_failure_argument": "Overlapping CPU masking with GPU matrix multiplications via dual CUDA streams may already hide 85%+ of host mask latency at small batch sizes.",
        "blind_spot": "Dynamic repository symbol tables mutate per file, requiring incremental delta patches into GPU CSR memory."
      }
    },
    {
      "id": "D3",
      "name": "Learned Activation-Space Symbolic Proof Folding",
      "one_sentence_axiom": "Project residual-stream activations into a continuous theorem-prover latent space to verify multi-line code blocks before emitting tokens.",
      "pattern_inversion": "Inverts post-hoc compiler checking by attempting semantic verification inside intermediate transformer layers.",
      "mechanism_equation": "Linear probe W_p in R^{k x d} maps layer-L hidden state h_L to soft proof-state vector z = sigmoid(W_p h_L); early-exit if ||z - z_valid||_2 < eps.",
      "change_of_kind_vs_degree": "Moves verification from discrete token output into continuous residual activations.",
      "nearest_priors": [
        {
          "work": "LayerSkip Early Exit (Elhoushi et al.)",
          "mechanism": "Exits transformer forward pass early on confident layers and verifies via self-speculation.",
          "exact_differentiator": "Uses token-entropy confidence rather than a semantic proof-state probe."
        },
        {
          "work": "Linear Probing for World Models (Li et al., Othello-GPT)",
          "mechanism": "Extracts board/state representations from intermediate residual streams via linear probes.",
          "exact_differentiator": "Used purely for mechanistic interpretability rather than live verification gating."
        },
        {
          "work": "Process Reward Models (Lightman et al.)",
          "mechanism": "Scores intermediate reasoning steps in token space to guide search.",
          "exact_differentiator": "Operates on decoded text steps rather than continuous hidden vectors."
        }
      ],
      "moat_tier": "B-Hard",
      "spike_48h_falsifier": {
        "experiment": "Train linear/MLP probe on layer-20 activations to predict real compiler pass/fail on 2,000 code edits.",
        "hardware": "1x RTX 5090 32 GB GDDR7",
        "binary_promote_threshold": "False-accept rate < 0.5% at >= 70% recall on unseen repositories",
        "binary_kill_threshold": "False-accept rate >= 2% (unsound verifier cannot replace compiler oracle)"
      },
      "honesty_ledger": {
        "confidence_0_1": 0.22,
        "strongest_failure_argument": "A continuous probe has non-zero false positives and provides zero formal soundness guarantee; invoking the real compiler takes milliseconds anyway.",
        "blind_spot": "Conflates correlation in residual activations with mathematical proof soundness."
      }
    }
  ],
  "cross_family_kill_verdicts": [
    {
      "candidate_id": "D1",
      "verdict": "MUTATE",
      "prosecutor_family": "orthogonal-family-B",
      "counter_physics": "BPE boundary misalignment breaks naive token-level |V_t| == 1 detection unless the automaton is explicitly compiled over the BPE byte-trie.",
      "required_mutation_or_graveyard_reason": "Fuse D1 with a BPE-byte-trie incremental transducer before running the 48h spike; reject any non-BPE-aligned prototype."
    },
    {
      "candidate_id": "D2",
      "verdict": "KEEP",
      "prosecutor_family": "orthogonal-family-B",
      "counter_physics": "Dual-stream CPU overlap narrows the win at batch=1, but at batch >= 16 or speculative tree width >= 32 host-device mask bandwidth saturates and L2 CSR wins cleanly.",
      "required_mutation_or_graveyard_reason": "Require batch=1 and batch=32 scaling curves in the 48h spike to confirm regime crossover."
    },
    {
      "candidate_id": "D3",
      "verdict": "KILL",
      "prosecutor_family": "orthogonal-family-B",
      "counter_physics": "Unsound soft probe violates Trust law: 2%-10% false acceptance on subtle off-by-one/type bugs while a real incremental compiler executes in < 5ms with 0% false accepts. Classic metaphor disguised as formal verification.",
      "required_mutation_or_graveyard_reason": "Graveyard: continuous activation probes cannot substitute for a deterministic compiler oracle."
    }
  ],
  "anti_mirage_trust_gate": {
    "magic_tier": "SPELL (fused compiler-automaton + GPU L2 CSR speculation)",
    "trust_floor": "REPLAYED (exact rejection-sampling distribution equivalence + zero-diff compiler oracle)",
    "mirage_veto_check": "PASS (D3 soft-probe Mirage killed; surviving D1+D2 preserve exact target token distribution under fixed RNG seed)",
    "differential_and_scaling_falsifier": "Run bit-identical differential test comparing accelerated D1+D2 output against unaccelerated target model across 200 seeds AND scaling curve across batch sizes 1, 4, 16, 32, 64"
  },
  "retrojection": "In T+18m systems textbooks, Zero-Entropy Compiler Spine Speculation paired with GPU-resident BPE-trie CSR kernels marked the moment code-generation inference stopped paying neural memory bandwidth to predict tokens already uniquely determined by the language's type system. Frontier labs missed it because their inference teams treated tokenizers and compilers as separate worlds, whereas MOGOS jointly owned the incremental compiler, BPE runtime, and single-GPU inference engine.",
  "uncertainty": {
    "crux": "Whether BPE subword merge boundaries still preserve >= 35% forced-span token fraction on real multi-file typed repositories.",
    "distribution": "P(net speedup >= 1.65x) = 0.55; P(1.30x..1.65x) = 0.30; P(< 1.30x kill) = 0.15",
    "scenarios": "Bull: 2.4x speedup combining forced spines + GPU L2 CSR at batch=32. Base: 1.75x speedup on typed code, 1.0x on prose. Bear: BPE fragmentation caps gain at 1.2x.",
    "sensitivity": "Highly sensitive to BPE-trie alignment overhead and fraction of free-text comments vs typed AST tokens.",
    "tripwire": "T+48h spike execution receipt: if forced-span fraction < 25% or net speedup < 1.30x on real Starscript/Rust trajectories, kill D1 immediately and pivot to pure D2 batch-32 L2 masking."
  }
}
```
