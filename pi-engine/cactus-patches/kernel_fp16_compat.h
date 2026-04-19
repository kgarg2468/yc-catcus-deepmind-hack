// Cactus FP16 arithmetic compatibility shim for ARMv8.0-a (Cortex-A72 / Pi 4).
// A72 supports FP16 *storage* + *conversion* (vld1q_f16, vcvt_f32_f16) but NOT FP16 *arithmetic* (vfmaq_f16, vmulq_f16, ...).
// This header provides emulated wrappers that upcast to FP32, compute, and downcast.
// Slower than native FP16 arithmetic but allows the same source on A72 and A76.
//
// Used on Pi 4 only. On Pi 5 / Apple / Snapdragon (ARMv8.2+), the original arm_neon.h intrinsics are used.
//
// Source files have vfmaq_f16(...) etc. rewritten to cactus_vfmaq_f16(...) by build_pi4_patch.sh.
#pragma once

#if defined(CACTUS_FP16_EMULATE)

#include <arm_neon.h>

static inline float16x8_t cactus_vfmaq_f16(float16x8_t acc, float16x8_t a, float16x8_t b) {
    float32x4_t a_lo = vcvt_f32_f16(vget_low_f16(a));
    float32x4_t a_hi = vcvt_f32_f16(vget_high_f16(a));
    float32x4_t b_lo = vcvt_f32_f16(vget_low_f16(b));
    float32x4_t b_hi = vcvt_f32_f16(vget_high_f16(b));
    float32x4_t acc_lo = vcvt_f32_f16(vget_low_f16(acc));
    float32x4_t acc_hi = vcvt_f32_f16(vget_high_f16(acc));
    acc_lo = vfmaq_f32(acc_lo, a_lo, b_lo);
    acc_hi = vfmaq_f32(acc_hi, a_hi, b_hi);
    return vcombine_f16(vcvt_f16_f32(acc_lo), vcvt_f16_f32(acc_hi));
}

static inline float16x8_t cactus_vfmsq_f16(float16x8_t acc, float16x8_t a, float16x8_t b) {
    float32x4_t a_lo = vcvt_f32_f16(vget_low_f16(a));
    float32x4_t a_hi = vcvt_f32_f16(vget_high_f16(a));
    float32x4_t b_lo = vcvt_f32_f16(vget_low_f16(b));
    float32x4_t b_hi = vcvt_f32_f16(vget_high_f16(b));
    float32x4_t acc_lo = vcvt_f32_f16(vget_low_f16(acc));
    float32x4_t acc_hi = vcvt_f32_f16(vget_high_f16(acc));
    acc_lo = vfmsq_f32(acc_lo, a_lo, b_lo);
    acc_hi = vfmsq_f32(acc_hi, a_hi, b_hi);
    return vcombine_f16(vcvt_f16_f32(acc_lo), vcvt_f16_f32(acc_hi));
}

#define CACTUS_FP16_BINOP(NAME, F32OP) \
static inline float16x8_t cactus_##NAME(float16x8_t a, float16x8_t b) { \
    float32x4_t a_lo = vcvt_f32_f16(vget_low_f16(a)); \
    float32x4_t a_hi = vcvt_f32_f16(vget_high_f16(a)); \
    float32x4_t b_lo = vcvt_f32_f16(vget_low_f16(b)); \
    float32x4_t b_hi = vcvt_f32_f16(vget_high_f16(b)); \
    float32x4_t r_lo = F32OP(a_lo, b_lo); \
    float32x4_t r_hi = F32OP(a_hi, b_hi); \
    return vcombine_f16(vcvt_f16_f32(r_lo), vcvt_f16_f32(r_hi)); \
}

CACTUS_FP16_BINOP(vmulq_f16, vmulq_f32)
CACTUS_FP16_BINOP(vaddq_f16, vaddq_f32)
CACTUS_FP16_BINOP(vsubq_f16, vsubq_f32)
CACTUS_FP16_BINOP(vdivq_f16, vdivq_f32)
CACTUS_FP16_BINOP(vmaxq_f16, vmaxq_f32)
CACTUS_FP16_BINOP(vminq_f16, vminq_f32)

static inline float16x8_t cactus_vabsq_f16(float16x8_t a) {
    float32x4_t a_lo = vcvt_f32_f16(vget_low_f16(a));
    float32x4_t a_hi = vcvt_f32_f16(vget_high_f16(a));
    a_lo = vabsq_f32(a_lo);
    a_hi = vabsq_f32(a_hi);
    return vcombine_f16(vcvt_f16_f32(a_lo), vcvt_f16_f32(a_hi));
}

static inline float16x4_t cactus_vadd_f16(float16x4_t a, float16x4_t b) {
    float32x4_t af = vcvt_f32_f16(a);
    float32x4_t bf = vcvt_f32_f16(b);
    return vcvt_f16_f32(vaddq_f32(af, bf));
}

#endif // CACTUS_FP16_EMULATE
