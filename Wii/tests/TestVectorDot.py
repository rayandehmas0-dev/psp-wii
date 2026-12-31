#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential tests for the paired-single multiplication used by VDOT/VHDP."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = root / "Core/MIPS/MIPSIntVFPU.cpp"
text = source.read_text(encoding="utf-8")
dot_start = text.index("void Int_VDot(MIPSOpcode op)")
dot_end = text.index("\n\tvoid Int_VHdp", dot_start)
dot = text[dot_start:dot_end]
hdp_start = text.index("void Int_VHdp(MIPSOpcode op)")
hdp_end = text.index("\n\tvoid Int_Vbfy", hdp_start)
hdp = text[hdp_start:hdp_end]
for handler, helper in ((dot, "Wii::VectorDotProduct"), (hdp, "Wii::VectorHorizontalDotProduct")):
    assert helper in handler
    assert "alignas(8) float s[4], t[4]" in handler
    assert "ApplySwizzleS(s, sz)" in handler and "ApplySwizzleT(t, sz)" in handler
    assert "ApplyPrefixD(&d, V_Single)" in handler
    assert "WriteVector(&d, V_Single, vd)" in handler
    assert "EatPrefixes()" in handler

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
static float RefDot(const float *s,const float *t,unsigned n) {
  float sum=0.0f;
  for(unsigned i=0;i<n;++i) sum += s[i]*t[i];
  return sum;
}
static float RefHdp(const float *s,const float *t,unsigned n) {
  float sum=0.0f;
  for(unsigned i=0;i<n;++i) sum += i==n-1 ? t[i] : s[i]*t[i];
  return sum;
}
int main() {
  uint32_t seed=0x5a17c3d9u;
  auto random=[&](){ seed^=seed<<13; seed^=seed>>17; seed^=seed<<5; return seed; };
  const uint32_t special[]={0x00000000u,0x80000000u,0x00000001u,0x807fffffu,
    0x7f800000u,0xff800000u,0x7fc12345u,0xffc54321u,
    0x3f800000u,0xbf800000u,0x00800000u,0x80800000u};
  unsigned checked=0;
  for(unsigned trial=0;trial<30000;++trial) {
    for(unsigned n=1;n<=4;++n) {
      alignas(8) float s[4]={},t[4]={};
      for(unsigned i=0;i<4;++i) {
        uint32_t a,b;
        if(trial<256) {
          a=special[(trial+i)%12];
          b=special[(trial*5+i+3)%12];
        } else {
          a=random(); b=random();
          if((trial&7)!=0) {
            a=(a&0x807fffffu)|(((a>>24)%254+1)<<23);
            b=(b&0x807fffffu)|(((b>>24)%254+1)<<23);
          }
        }
        s[i]=Float(a); t[i]=Float(b);
      }
      const float expectedDot=RefDot(s,t,n);
      const float actualDot=Wii::VectorDotProduct(s,t,n);
      if(!Same(expectedDot,actualDot)) {
        std::printf("VDOT mismatch trial=%u n=%u expected=%08x actual=%08x\n",
                    trial,n,Bits(expectedDot),Bits(actualDot)); return 1;
      }
      const float expectedHdp=RefHdp(s,t,n);
      const float actualHdp=Wii::VectorHorizontalDotProduct(s,t,n);
      if(!Same(expectedHdp,actualHdp)) {
        std::printf("VHDP mismatch trial=%u n=%u expected=%08x actual=%08x\n",
                    trial,n,Bits(expectedHdp),Bits(actualHdp)); return 1;
      }
      ++checked;
    }
  }
  assert(Wii::VectorHorizontalDotProduct(nullptr,nullptr,0)==0.0f);
  std::printf("PASS: %u VDOT/VHDP comparisons; ordered accumulation, exceptional values, subnormals, signed zero\n",checked);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-dot-", dir=root) as d:
    cpp=Path(d)/"test.cpp"; exe=Path(d)/"test"
    cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined",
        "-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
