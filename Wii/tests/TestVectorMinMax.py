#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential tests for the VFPU VMIN/VMAX helper and exceptional-value fallback."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
code = r'''
#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include "Wii/VectorArithmetic.h"

static uint32_t Bits(float value) {
  uint32_t bits;
  std::memcpy(&bits, &value, 4);
  return bits;
}
static float Float(uint32_t bits) {
  float value;
  std::memcpy(&value, &bits, 4);
  return value;
}
static float Reference(unsigned operation, float s, float t) {
  const uint32_t sb = Bits(s), tb = Bits(t);
  const bool special = ((sb & 0x7f800000u) == 0x7f800000u) ||
                       ((tb & 0x7f800000u) == 0x7f800000u);
  if (special) {
    const int32_t si = int32_t(sb), ti = int32_t(tb);
    int32_t result;
    if (si < 0 && ti < 0) {
      if (operation == 0) result = ti < si ? si : ti;
      else result = ti < si ? ti : si;
    } else {
      if (operation == 0) result = si < ti ? si : ti;
      else result = ti < si ? si : ti;
    }
    return Float(uint32_t(result));
  }
  return operation == 0 ? (s < t ? s : t) : (s > t ? s : t);
}
int main() {
  uint32_t seed = 0x9137a5u;
  auto random = [&]() -> uint32_t {
    seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed;
  };
  const uint32_t special[] = {
    0x00000000u, 0x80000000u, 0x00000001u, 0x807fffffu,
    0x7f800000u, 0xff800000u, 0x7fc12345u, 0xffc54321u,
    0x7f812345u, 0xff812345u, 0x3f800000u, 0xbf800000u
  };
  unsigned cases = 0;
  for (unsigned trial = 0; trial < 20000; ++trial) {
    for (unsigned n = 1; n <= 4; ++n) {
      alignas(8) float s[4], t[4], actual[4];
      for (unsigned lane = 0; lane < n; ++lane) {
        uint32_t a = random(), b = random();
        if (trial < 128) {
          a = special[(trial + lane) % (sizeof(special)/sizeof(special[0]))];
          b = special[(trial * 3 + lane + 1) % (sizeof(special)/sizeof(special[0]))];
        } else {
          a = (a & 0x807fffffu) | (((a >> 24) % 254 + 1) << 23);
          b = (b & 0x807fffffu) | (((b >> 24) % 254 + 1) << 23);
        }
        s[lane] = Float(a); t[lane] = Float(b);
      }
      for (unsigned op = 0; op < 2; ++op) {
        Wii::VectorMinMax<0>(actual, s, t, 0);
        if (op == 0) Wii::VectorMinMax<0>(actual, s, t, n);
        else Wii::VectorMinMax<1>(actual, s, t, n);
        for (unsigned lane = 0; lane < n; ++lane)
          assert(Bits(actual[lane]) == Bits(Reference(op, s[lane], t[lane])));
        ++cases;
      }
      // Destination/source aliasing must retain scalar order semantics.
      float aliasS[4], aliasT[4];
      std::memcpy(aliasS, s, sizeof(s));
      std::memcpy(aliasT, t, sizeof(t));
      Wii::VectorMinMax<0>(aliasS, aliasS, aliasT, n);
      for (unsigned lane = 0; lane < n; ++lane)
        assert(Bits(aliasS[lane]) == Bits(Reference(0, s[lane], t[lane])));
      std::memcpy(aliasS, s, sizeof(s));
      std::memcpy(aliasT, t, sizeof(t));
      Wii::VectorMinMax<1>(aliasT, aliasS, aliasT, n);
      for (unsigned lane = 0; lane < n; ++lane)
        assert(Bits(aliasT[lane]) == Bits(Reference(1, s[lane], t[lane])));
    }
  }
  std::printf("PASS: %u VMIN/VMAX vector comparisons, exceptional payloads, subnormals, signed zero, and aliasing\n", cases);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-minmax-", dir=root) as d:
    cpp = Path(d) / "test.cpp"
    exe = Path(d) / "test"
    cpp.write_text(code, encoding="utf-8")
    subprocess.run([
        "g++", "-std=c++11", "-O2", "-fsanitize=undefined",
        "-fno-sanitize-recover=all", "-I" + str(root),
        str(cpp), "-o", str(exe)
    ], check=True)
    subprocess.run([str(exe.resolve())], check=True)
