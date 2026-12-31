#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential tests for the VBFY paired-single add/sub lowering."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vbfy(MIPSOpcode op)")
end = source.index("\n\tvoid Int_Vsrt1", start)
handler = source[start:end]
assert "Wii::VectorButterfly(d, s, n, (op & 0x10000) != 0)" in handler
assert "alignas(8) float s[4]" in handler and "alignas(8) float d[4]" in handler
assert "ApplyPrefixD(d, sz)" in handler and "WriteVector(d, sz, vd)" in handler

code = r'''
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "Wii/VectorArithmetic.h"
static uint32_t Bits(float v) { uint32_t b; std::memcpy(&b,&v,4); return b; }
static float Float(uint32_t b) { float v; std::memcpy(&v,&b,4); return v; }
static bool Same(float a,float b) {
  if (std::isnan(a) && std::isnan(b)) return true;
  return Bits(a)==Bits(b);
}
static void Ref(float *d,const float *s,unsigned n,bool second) {
  if (second) {
    d[0]=s[0]+s[2]; d[1]=s[1]+s[3];
    d[2]=s[0]-s[2]; d[3]=s[1]-s[3];
  } else {
    d[0]=s[0]+s[1]; d[1]=s[0]-s[1];
    if(n==4) { d[2]=s[2]+s[3]; d[3]=s[2]-s[3]; }
  }
}
int main() {
  uint32_t seed=0xa529c31du;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  unsigned checked=0;
  for(unsigned trial=0;trial<20000;++trial) {
    for(unsigned sizeIndex=0;sizeIndex<2;++sizeIndex) {
      const unsigned n=sizeIndex==0?2u:4u;
      for(unsigned mode=0;mode<(n==4?2u:1u);++mode) {
        alignas(8) float s[4],actual[4],expected[4];
        for(unsigned i=0;i<4;++i) {
          uint32_t bits;
          if(trial<128) bits=special[(trial+i*3)%10];
          else { bits=random(); if((trial&7)!=0) bits=(bits&0x807fffffu)|(((bits>>24)%254+1)<<23); }
          s[i]=Float(bits);
          actual[i]=Float(0x4a123456u); expected[i]=actual[i];
        }
        Ref(expected,s,n,mode!=0);
        Wii::VectorButterfly(actual,s,n,mode!=0);
        for(unsigned i=0;i<n;++i) if(!Same(expected[i],actual[i])) {
          std::printf("VBFY mismatch trial=%u n=%u mode=%u lane=%u exp=%08x got=%08x\n",
              trial,n,mode,i,Bits(expected[i]),Bits(actual[i])); return 1;
        }
        ++checked;
      }
    }
  }
  std::printf("PASS: %u VBFY pair-pattern comparisons across finite and exceptional inputs\n",checked);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-butterfly-", dir=root) as d:
    cpp=Path(d)/"test.cpp"; exe=Path(d)/"test"
    cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined",
        "-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
