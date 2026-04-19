# Phase 0 — Cactus on Pi 4

## Status: PASS (with patches)

## What was done

1. Built libcactus.so on Pi 4 (DietPi/Bookworm aarch64).
2. Hit blocker: cactus assumed ARMv8.2-a (Pi 5 / A76). Pi 4 = A72 = ARMv8.0-a → SIGILL on inference.
3. Patches:
   - **`kernel_fp16_compat.h`**: emulates FP16 vector arithmetic via vcvt_f32_f16 + f32 ops + vcvt_f16_f32. ~10 ops/intrinsic.
   - **sed-replace** of vfmaq_f16/vmulq_f16/vaddq_f16/vsubq_f16/vfmsq_f16/vmaxq_f16/vminq_f16/vabsq_f16/vdivq_f16/vadd_f16 across 9 .cpp files → cactus_* equivalents.
   - **`telemetry.cpp`**: added missing `#include <iomanip>` (upstream bug under gcc 12).
   - **`CMakeLists.txt`**:
     - Non-Apple branch `-march=armv8-a+crc+crypto -mcpu=cortex-a72 -mtune=cortex-a72 -funroll-loops`.
     - Drop `__ARM_FEATURE_FP16_VECTOR_ARITHMETIC`, `DOTPROD`, `MATMUL_INT8` macros.
     - Add `CACTUS_FP16_EMULATE=1`.
     - Skip `kernel_i8mm.cpp` build entirely (A72 can't run i8mm).
   - **`kernel_matmul.cpp`**: optimized DOTPROD fallback `cactus_dotq_with_pattern` — 4 instructions vs original 8 (uses `vpaddq_s32`).

## Bench (Qwen3.5-0.8B INT4, single 4-core Pi 4 4 GB)

| Step | prefill tok/s | decode tok/s |
|---|---|---|
| Initial A72-safe build | 8.05 | 1.27 |
| + mtune + funroll | 9.14 | 2.65 |
| + dotq fallback rewrite | **10.82** | **2.99** |

Load time ~2.3s. RSS ~900 MB.

## Profile (perf, 25s sample, decode phase)

```
37.13%  cactus_gemv_int8       (no DOTPROD hardware)
36.86%  cactus_gemv_int4       (no DOTPROD hardware)
 3.19%  cactus_fp16_to_fp32
 3.10%  cactus_fp32_to_fp16
 2.04%  cactus_gated_deltanet_decode_f16
```

74% in GEMV. Bottleneck is missing DOTPROD/I8MM hardware. Software cannot recover much more.

## Files patched (backups at *.preA72)

- cactus/CMakeLists.txt
- cactus/kernel/kernel_matmul.cpp
- cactus/kernel/kernel_altup.cpp
- cactus/kernel/kernel_attention.cpp
- cactus/kernel/kernel_bilstm.cpp
- cactus/kernel/kernel_blas.cpp
- cactus/kernel/kernel_conv.cpp
- cactus/kernel/kernel_deltanet.cpp
- cactus/kernel/kernel_lstm.cpp
- cactus/kernel/kernel_nn.cpp
- cactus/kernel/kernel_quants.cpp
- cactus/telemetry/telemetry.cpp
- cactus/kernel/kernel_fp16_compat.h (new)

## v1 budget at 3 tok/s decode

- Voice intent (~30 token output): ~10 s on Pi
- Whisper-tiny 3s clip: ~2-4 s
- Pi-side total: ~12-15 s per command
- Mac mobile-use planner runs separately, faster (Cactus on Mac = native FP16+DOTPROD)
- End-to-end button → sim: ~25-35 s

