# Layer 3: Silicon Roofline Reference, Oracle Commands & Falsifier Templates

## Hardware Roofline Constants (Exact Reference Bounds)
| GPU Target | Usable VRAM | HBM Bandwidth | FP16/BF16 Tensor | FP8 Tensor | NVFP4 Tensor | Hourly Ref |
|---|---:|---:|---:|---:|---:|---:|
| RTX PRO 6000 Blackwell (SM120) | `95.6 GB` | `1,792 GB/s` | `~500 TFLOPS` | `~1,000 TFLOPS` | `~2,000 TFLOPS` | `$0.76/hr` |
| RTX 4090 Ada (SM89) | `23.52 GB` | `1,008 GB/s` | `~330 TFLOPS` | `~660 TFLOPS` | N/A (emulated) | `$0.15/hr` |

## Mandatory Roofline Sanity Formula (Include in Every Speed Proposal)
```python
def roofline_step_ms(weight_bytes: float, flops: float, bw_gb_s: float, tflops: float) -> dict:
    mem_ms = (weight_bytes / (bw_gb_s * 1e9)) * 1e3
    cmp_ms = (flops / (tflops * 1e12)) * 1e3
    bound = "MEMORY_BOUND" if mem_ms >= cmp_ms else "COMPUTE_BOUND"
    return {"mem_ms": round(mem_ms, 3), "cmp_ms": round(cmp_ms, 3), "floor_ms": round(max(mem_ms, cmp_ms), 3), "bound": bound}
```

## Mandatory Runnable Falsifier Contract (`falsifiers/test_PNNN_<slug>.py`)
Every proposal falsifier MUST:
1. Run deterministically in `< 5s` using pure Python + stdlib / NumPy (zero network downloads, zero mocked `assert True`).
2. Test BOTH:
   - **Baseline failure / limitation** (proving the problem actually exists under the exact equations), AND
   - **Proposed mechanism improvement + invariant preservation** (e.g., constant-V zero variance `< 1e-6`, VRAM `<= 23.52 GB`, roofline floor respected, SNR/PSNR or variance reduction verified, KL bound respected, zero NaN/Inf).
3. Print one clean machine-readable JSON summary line `FALSIFIER_PASS: {...}` and exit `0` (or non-zero on failure).

## Canonical Arena Verification Command
```bash
python3 verify_arena.py
```
`verify_arena.py` mechanically enforces:
- Zero U+2014 em dashes across all `.md`, `.py`, and `.json` files.
- Every `proposals/PNNN_*.md` contains required headings (`Physics Inversion`, `Equations`, `Roofline`, `Nearest Real Priors`, `Kill Thresholds`) and has a matching executable `falsifiers/test_PNNN_*.py` that exits `0`.
- Every `eviscerations/E_PNNN*.md` contains an explicit binding verdict line `VERDICT: KILL`, `VERDICT: MUTATE`, or `VERDICT: KEEP`.
- Every `falsifiers/*.py` executes cleanly with `exit 0` and prints a non-empty verification receipt.
