// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <cstring>

namespace Wii {
inline uint32_t VectorFloatBits(const float *value) {
  uint32_t bits;
  std::memcpy(&bits, value, sizeof(bits));
  return bits;
}

inline bool IsNormalFiniteVectorFloat(const float *value) {
  const uint32_t exponent = VectorFloatBits(value) & 0x7f800000u;
  // Zero, subnormal, infinity, and NaN use the scalar reference path.
  return exponent != 0 && exponent != 0x7f800000u;
}

inline bool IsNaNOrInfinityVectorFloat(const float *value) {
  return (VectorFloatBits(value) & 0x7f800000u) == 0x7f800000u;
}

// Exact scalar semantics used by the upstream VFPU VMIN/VMAX handler.
// Operation 0 is min(t, s); operation 1 is max(t, s). NaN and infinity
// ordering is intentionally bit-based, matching the reference interpreter.
template<unsigned Operation>
inline float VectorMinMaxReferenceValue(float s, float t) {
  if (IsNaNOrInfinityVectorFloat(&s) || IsNaNOrInfinityVectorFloat(&t)) {
    const int32_t sb = int32_t(VectorFloatBits(&s));
    const int32_t tb = int32_t(VectorFloatBits(&t));
    int32_t result;
    if (sb < 0 && tb < 0) {
      // For two negative values, VMIN takes max(t,s), VMAX takes min(t,s).
      if (Operation == 0)
        result = tb < sb ? sb : tb;
      else
        result = tb < sb ? tb : sb;
    } else {
      // Otherwise VMIN takes min(t,s), VMAX takes max(t,s).
      if (Operation == 0)
        result = sb < tb ? sb : tb;
      else
        result = tb < sb ? sb : tb;
    }
    float value;
    std::memcpy(&value, &result, sizeof(value));
    return value;
  }
  // Preserve the upstream std::min(t,s) / std::max(t,s) tie behaviour.
  return Operation == 0 ? (s < t ? s : t) : (s > t ? s : t);
}

#if defined(WII_PAIRED_SINGLE) && defined(__powerpc__) && !defined(PPSSPP_WII_PORTABLE_TEST)
inline void ExecutePairedSingle(unsigned operation, float *destination,
                                const float *source, const float *other) {
#define WII_PS_BINARY(instruction) \
  __asm__ volatile( \
      "psq_l 0,0(%1),0,0\\n\\t" \
      "psq_l 1,0(%2),0,0\\n\\t" \
      instruction " 0,0,1\\n\\t" \
      "psq_st 0,0(%0),0,0" \
      : : "b"(destination), "b"(source), "b"(other) \
      : "fr0", "fr1", "memory")
  switch (operation) {
    case 0: WII_PS_BINARY("ps_add"); break;
    case 1: WII_PS_BINARY("ps_sub"); break;
    case 2: WII_PS_BINARY("ps_mul"); break;
    case 3: WII_PS_BINARY("ps_div"); break;
    case 4:  // VMIN: if (source - other) >= 0 choose other, else source.
      __asm__ volatile(
          "psq_l 0,0(%1),0,0\\n\\t"
          "psq_l 1,0(%2),0,0\\n\\t"
          "ps_sub 2,0,1\\n\\t"
          "ps_sel 0,2,1,0\\n\\t"
          "psq_st 0,0(%0),0,0"
          : : "b"(destination), "b"(source), "b"(other)
          : "fr0", "fr1", "fr2", "memory");
      break;
    case 5:  // VMAX: if (source - other) >= 0 choose source, else other.
      __asm__ volatile(
          "psq_l 0,0(%1),0,0\\n\\t"
          "psq_l 1,0(%2),0,0\\n\\t"
          "ps_sub 2,0,1\\n\\t"
          "ps_sel 0,2,0,1\\n\\t"
          "psq_st 0,0(%0),0,0"
          : : "b"(destination), "b"(source), "b"(other)
          : "fr0", "fr1", "fr2", "memory");
      break;
    default: break;
  }
#undef WII_PS_BINARY
}

// Validate each paired-single operation independently. A precision mismatch
// in VDIV or VMIN/VMAX must not disable already-proven VADD/VSUB/VMUL paths.
// GQR0 is checked on every call because it is shared console state.
inline bool PairedSingleArithmeticEnabled(unsigned operation) {
  if (operation >= 6)
    return false;
  // HID2[PSE] (bit 2) enables paired-single arithmetic; HID2[LSQE]
  // (bit 0) enables paired-single quantized loads/stores. Do not toggle either
  // bit here: changing PSE requires instruction-cache synchronization.
  static int pairedSingleMode = 0;
  if (pairedSingleMode == 0) {
    unsigned hid2;
    __asm__ volatile("mfspr %0,920" : "=r"(hid2));
    pairedSingleMode = (hid2 & 0xa0000000u) == 0xa0000000u ? 1 : -1;
  }
  if (pairedSingleMode < 0)
    return false;
  unsigned gqr0;
  __asm__ volatile("mfspr %0,912" : "=r"(gqr0));
  if (gqr0 != 0)
    return false;
  static unsigned validatedMask = 0;
  static unsigned enabledMask = 0;
  const unsigned bit = 1u << operation;
  if (!(validatedMask & bit)) {
    bool passed = true;
    uint32_t seed = 0x51f15e5du;
    for (unsigned trial = 0; trial < 128 && passed; ++trial) {
      alignas(8) float a[2], b[2], actual[2];
      for (unsigned lane = 0; lane < 2; ++lane) {
        seed = seed * 1664525u + 1013904223u;
        const uint32_t mantissaA = seed & 0x007fffffu;
        seed = seed * 1664525u + 1013904223u;
        const uint32_t mantissaB = seed & 0x007fffffu;
        const uint32_t signA = seed & 0x80000000u;
        const uint32_t signB = (seed << 7) & 0x80000000u;
        const uint32_t bitsA = 0x3f800000u | mantissaA | signA;
        const uint32_t bitsB = 0x3f800000u | mantissaB | signB;
        std::memcpy(&a[lane], &bitsA, sizeof(bitsA));
        std::memcpy(&b[lane], &bitsB, sizeof(bitsB));
      }
      ExecutePairedSingle(operation, actual, a, b);
      for (unsigned lane = 0; lane < 2; ++lane) {
        float expected;
        switch (operation) {
          case 0: expected = a[lane] + b[lane]; break;
          case 1: expected = a[lane] - b[lane]; break;
          case 2: expected = a[lane] * b[lane]; break;
          case 3: expected = a[lane] / b[lane]; break;
          case 4: expected = VectorMinMaxReferenceValue<0>(a[lane], b[lane]); break;
          default: expected = VectorMinMaxReferenceValue<1>(a[lane], b[lane]); break;
        }
        if (VectorFloatBits(&actual[lane]) != VectorFloatBits(&expected)) {
          passed = false;
          break;
        }
      }
    }
    validatedMask |= bit;
    if (passed)
      enabledMask |= bit;
  }
  return (enabledMask & bit) != 0;
}
#endif

// Inputs have already been gathered and prefixed by the VFPU handler. Output
// masks and saturation remain in the handler. Preserve scalar rounding and
// never fuse/reassociate operations.
template<unsigned Operation>
#if defined(__GNUC__) && !defined(__clang__)
__attribute__((noinline,optimize("Os")))
#endif
void VectorArithmetic(float *d,const float *s,const float *t,unsigned n) {
  unsigned i=0;
#if defined(WII_PAIRED_SINGLE) && defined(__powerpc__) && !defined(PPSSPP_WII_PORTABLE_TEST)
  const std::uintptr_t db=reinterpret_cast<std::uintptr_t>(d);
  const std::uintptr_t sb=reinterpret_cast<std::uintptr_t>(s);
  const std::uintptr_t tb=reinterpret_cast<std::uintptr_t>(t);
  const std::uintptr_t bytes=std::uintptr_t(n)*sizeof(float);
  const bool aliases=(db<sb+bytes&&sb<db+bytes) ||
      (db<tb+bytes&&tb<db+bytes);
  if(Operation<4 && n>=2 && !aliases && PairedSingleArithmeticEnabled(Operation)) {
    for(;i+1<n;i+=2) {
      const bool safeInputs =
          IsNormalFiniteVectorFloat(s+i) && IsNormalFiniteVectorFloat(s+i+1) &&
          IsNormalFiniteVectorFloat(t+i) && IsNormalFiniteVectorFloat(t+i+1);
      if (safeInputs) {
        ExecutePairedSingle(Operation,d+i,s+i,t+i);
        // Exceptional results can flush subnormals or differ at underflow.
        for (unsigned lane=0;lane<2;++lane) {
          if (!IsNormalFiniteVectorFloat(d+i+lane)) {
            if(Operation==0)d[i+lane]=s[i+lane]+t[i+lane];
            if(Operation==1)d[i+lane]=s[i+lane]-t[i+lane];
            if(Operation==2)d[i+lane]=s[i+lane]*t[i+lane];
            if(Operation==3)d[i+lane]=s[i+lane]/t[i+lane];
          }
        }
      } else {
        for (unsigned lane=0;lane<2;++lane) {
          if(Operation==0)d[i+lane]=s[i+lane]+t[i+lane];
          if(Operation==1)d[i+lane]=s[i+lane]-t[i+lane];
          if(Operation==2)d[i+lane]=s[i+lane]*t[i+lane];
          if(Operation==3)d[i+lane]=s[i+lane]/t[i+lane];
        }
      }
    }
  }
#endif
  for(;i<n;++i) {
    if(Operation==0)d[i]=s[i]+t[i];
    if(Operation==1)d[i]=s[i]-t[i];
    if(Operation==2)d[i]=s[i]*t[i];
    if(Operation==3)d[i]=s[i]/t[i];
  }
}

// VDOT uses paired-single multiplication for lane pairs, but retains the
// interpreter's left-to-right scalar accumulation order.
inline float VectorDotProduct(const float *s, const float *t, unsigned n) {
  alignas(8) float products[4] = {};
  VectorArithmetic<2>(products, s, t, n);
  float sum = 0.0f;
  for (unsigned i = 0; i < n; ++i)
    sum += products[i];
  return sum;
}

// VHDP multiplies every lane except the last; its final term is t[n-1].
// Multiplication stays on the validated VMUL path and addition order matches
// Int_VHdp exactly. n==0 is guarded even though encoded VFPU sizes are nonzero.
inline float VectorHorizontalDotProduct(const float *s, const float *t,
                                        unsigned n) {
  if (n == 0)
    return 0.0f;
  alignas(8) float products[4] = {};
  if (n > 1)
    VectorArithmetic<2>(products, s, t, n - 1);
  float sum = 0.0f;
  for (unsigned i = 0; i < n; ++i)
    sum += i == n - 1 ? t[i] : products[i];
  return sum;
}

// VBFY consists of independent pairwise sums and differences, so each
// result lane can use the validated paired-single ADD/SUB path without
// changing the reference operation order.
inline void VectorButterfly(float *d, const float *s, unsigned n,
                            bool secondPattern) {
  alignas(8) float left[4] = {};
  alignas(8) float right[4] = {};
  alignas(8) float sums[4] = {};
  alignas(8) float differences[4] = {};
  unsigned pairs = 1;
  if (secondPattern) {
    left[0] = s[0]; left[1] = s[1];
    right[0] = s[2]; right[1] = s[3];
    pairs = 2;
  } else {
    left[0] = s[0]; right[0] = s[1];
    if (n == 4) {
      left[1] = s[2]; right[1] = s[3];
      pairs = 2;
    }
  }
  VectorArithmetic<0>(sums, left, right, pairs);
  VectorArithmetic<1>(differences, left, right, pairs);
  if (secondPattern) {
    d[0] = sums[0]; d[1] = sums[1];
    d[2] = differences[0]; d[3] = differences[1];
  } else {
    d[0] = sums[0]; d[1] = differences[0];
    if (n == 4) {
      d[2] = sums[1]; d[3] = differences[1];
    }
  }
}

// VMMUL: batch independent products for each output element, then accumulate
// in the exact left-to-right order used by Int_Vmmul. PSP matrices are stored
// in four-float rows even when the active matrix side is 2 or 3.
inline void VectorMatrixMultiply(float *d, const float *s, const float *t,
                                 unsigned n) {
  alignas(8) float left[4] = {};
  alignas(8) float right[4] = {};
  alignas(8) float products[4] = {};
  for (unsigned row = 0; row < n; ++row) {
    for (unsigned column = 0; column < n; ++column) {
      for (unsigned k = 0; k < n; ++k) {
        left[k] = s[column * 4 + k];
        right[k] = t[row * 4 + k];
      }
      VectorArithmetic<2>(products, left, right, n);
      float sum = 0.0f;
      for (unsigned k = 0; k < n; ++k)
        sum += products[k];
      d[row * 4 + column] = sum;
    }
  }
}

// VDET computes s0*t1 - s1*t0. Pair only independent products; preserve
// the interpreter's final scalar subtraction order.
inline float VectorDeterminant(const float *s, const float *t) {
  alignas(8) float left[2] = {s[0], s[1]};
  alignas(8) float right[2] = {t[1], t[0]};
  alignas(8) float products[2] = {};
  VectorArithmetic<2>(products, left, right, 2);
  return products[0] - products[1];
}

// VTFM2/3/4 computes one matrix-row/vector dot product per output lane.
// The ordinary form starts with the first product (not +0), while the
// homogeneous form starts at +0 and adds the final matrix column unscaled.
// This preserves the pinned interpreter's distinct IEEE accumulation paths.
inline void VectorMatrixTransform(float *d, const float *matrix,
                                  const float *vector, unsigned n,
                                  bool homogeneous) {
  if (!d || !matrix || !vector || n == 0 || n > 4)
    return;
  alignas(8) float left[4] = {};
  alignas(8) float right[4] = {};
  alignas(8) float products[4] = {};
  const unsigned productCount = n - (homogeneous ? 1u : 0u);
  for (unsigned row = 0; row < n; ++row) {
    for (unsigned k = 0; k < productCount; ++k) {
      left[k] = matrix[row * 4 + k];
      right[k] = vector[k];
    }
    if (productCount != 0)
      VectorArithmetic<2>(products, left, right, productCount);
    if (homogeneous) {
      float sum = 0.0f;
      for (unsigned k = 0; k < productCount; ++k)
        sum += products[k];
      sum += matrix[row * 4 + n - 1];
      d[row] = sum;
    } else {
      float sum = products[0];
      for (unsigned k = 1; k < productCount; ++k)
        sum += products[k];
      d[row] = sum;
    }
  }
}

// Operation 0 is VMIN; operation 1 is VMAX. Only normal finite pairs reach
// Broadway paired-single compare/select. All IEEE exceptional values use the
// exact bit-oriented upstream VFPU reference semantics above.
template<unsigned Operation>
#if defined(__GNUC__) && !defined(__clang__)
__attribute__((noinline,optimize("Os")))
#endif
void VectorMinMax(float *d,const float *s,const float *t,unsigned n) {
  unsigned i=0;
#if defined(WII_PAIRED_SINGLE) && defined(__powerpc__) && !defined(PPSSPP_WII_PORTABLE_TEST)
  const std::uintptr_t db=reinterpret_cast<std::uintptr_t>(d);
  const std::uintptr_t sb=reinterpret_cast<std::uintptr_t>(s);
  const std::uintptr_t tb=reinterpret_cast<std::uintptr_t>(t);
  const std::uintptr_t bytes=std::uintptr_t(n)*sizeof(float);
  const bool aliases=(db<sb+bytes&&sb<db+bytes) ||
      (db<tb+bytes&&tb<db+bytes);
  if(Operation<2 && n>=2 && !aliases &&
     PairedSingleArithmeticEnabled(Operation+4)) {
    for(;i+1<n;i+=2) {
      const bool safeInputs =
          IsNormalFiniteVectorFloat(s+i) && IsNormalFiniteVectorFloat(s+i+1) &&
          IsNormalFiniteVectorFloat(t+i) && IsNormalFiniteVectorFloat(t+i+1);
      if(safeInputs) {
        ExecutePairedSingle(Operation+4,d+i,s+i,t+i);
        for(unsigned lane=0;lane<2;++lane) {
          if(!IsNormalFiniteVectorFloat(d+i+lane))
            d[i+lane]=VectorMinMaxReferenceValue<Operation>(s[i+lane],t[i+lane]);
        }
      } else {
        for(unsigned lane=0;lane<2;++lane)
          d[i+lane]=VectorMinMaxReferenceValue<Operation>(s[i+lane],t[i+lane]);
      }
    }
  }
#endif
  for(;i<n;++i)
    d[i]=VectorMinMaxReferenceValue<Operation>(s[i],t[i]);
}
}
