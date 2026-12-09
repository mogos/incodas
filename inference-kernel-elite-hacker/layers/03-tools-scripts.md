# Layer 3: Exact Hardware Specs, Roofline Calculators & Verification Gates

## Hardware Constants (Exact Silicon Bounds)
| Target GPU | Arch | SMs | Usable VRAM | HBM BW (Peak / Eff 70%) | Regs/SM | Max SMEM/SM | FP16/BF16 Peak | FP8 Peak | NVFP4 Peak |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| RTX PRO 6000 Blackwell | `sm_120` | `188` | `95.6 GB` | `1,792 / 1,254 GB/s` | `65,536` | `100 KB` | `~500 TF` | `~1,000 TF` | `~2,000 TF` |
| RTX 5090 Blackwell | `sm_120` | `170` | `31.8 GB` | `1,792 / 1,254 GB/s` | `65,536` | `100 KB` | `~419 TF` | `~838 TF` | `~1,676 TF` |
| RTX 4090 Ada | `sm_89` | `128` | `23.52 GB` | `1,008 / 706 GB/s` | `65,536` | `100 KB` | `~330 TF` | `~660 TF` | Emulated |

## Exact Full-Stream Roofline & Occupancy Helper (Python Reference)
```python
def honest_kernel_roofline(
    weight_bytes: float,
    scale_bytes: float,
    kv_bytes: float,
    act_bytes: float,
    flops: float,
    bw_peak_gb_s: float,
    tflops_peak: float,
    bw_eff: float = 0.70,
    mfu: float = 0.35,
    launch_overhead_ms: float = 0.02,
) -> dict:
    total_bytes = weight_bytes + scale_bytes + kv_bytes + act_bytes
    mem_ms = (total_bytes / (bw_peak_gb_s * bw_eff * 1e9)) * 1e3
    cmp_ms = (flops / (tflops_peak * mfu * 1e12)) * 1e3
    floor_ms = max(mem_ms, cmp_ms) + launch_overhead_ms
    return {
        "total_mb": round(total_bytes / 1e6, 3),
        "mem_ms": round(mem_ms, 4),
        "cmp_ms": round(cmp_ms, 4),
        "floor_ms": round(floor_ms, 4),
        "bound": "MEMORY" if mem_ms >= cmp_ms else "COMPUTE",
    }

def check_occupancy(regs_per_thread: int, threads_per_cta: int, smem_bytes_per_cta: int, max_smem_sm: int = 102400) -> dict:
    # SM89/SM120: 65,536 32-bit regs/SM allocated in 256-reg warp granularity
    warps_per_cta = (threads_per_cta + 31) // 32
    regs_per_warp = ((regs_per_thread * 32 + 255) // 256) * 256
    ctas_by_reg = 65536 // max(1, regs_per_warp * warps_per_cta)
    ctas_by_smem = max_smem_sm // max(1, smem_bytes_per_cta) if smem_bytes_per_cta > 0 else 32
    ctas_by_threads = 1536 // max(1, threads_per_cta)
    active_ctas = min(ctas_by_reg, ctas_by_smem, ctas_by_threads)
    return {"active_ctas_per_sm": active_ctas, "active_warps_per_sm": active_ctas * warps_per_cta, "spills_risk": regs_per_thread > 128}
```

## Mandatory CUDA/PTX Compile Check (When Building Real `.cu` Kernels)
```bash
nvcc -O3 -std=c++20 -arch=sm_120 -Xptxas=-v kernel.cu -o kernel_bench
# Gate: grep for "0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads"
```

## Arena Verification Command
```bash
python3 verify_arena.py
```
All falsifiers MUST run deterministically (`< 15s`, zero external network calls, zero mocked passes, zero U+2014 em dashes) and print `FALSIFIER_PASS: {...}` or `ATTACK_RECEIPT: {...}`.
