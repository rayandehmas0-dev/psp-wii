#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential test for VCRS lane products through guarded VMUL."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vcrs(MIPSOpcode op)")
end = source.index("\n\tvoid Int_Vdet", start)
handler = source[start:end]
assert "alignas(8) float left[4] = {s[1], s[2], s[0], 0.0f}" in handler
assert "alignas(8) float right[4] = {t[2], t[0], t[1], 0.0f}" in handler
assert "Wii::VectorArithmetic<2>(d, left, right, 3)" in handler
assert "ApplyPrefixD(d, sz)" in handler and "WriteVector(d, sz, vd)" in handler

code = r'''
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "Wii/VectorArithmetic.h"
static uint32_t Bits(float v){uint32_t b;std::memcpy(&b,&v,4);return b;}
static float Float(uint32_t b){float v;std::memcpy(&v,&b,4);return v;}
static bool Same(float a,float b){if(std::isnan(a)&&std::isnan(b))return true;return Bits(a)==Bits(b);}
int main(){
  uint32_t seed=0x9b8e15d3u;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  for(unsigned trial=0;trial<40000;++trial){
    alignas(8) float s[4]={},t[4]={},left[4]={},right[4]={},actual[4]={};
    for(unsigned i=0;i<3;++i){
      uint32_t a=trial<128?special[(trial+i*3)%10]:random();
      uint32_t b=trial<128?special[(trial*3+i+1)%10]:random();
      if(trial>=128 && (trial&7)!=0){a=(a&0x807fffffu)|(((a>>24)%254+1)<<23);b=(b&0x807fffffu)|(((b>>24)%254+1)<<23);}
      s[i]=Float(a);t[i]=Float(b);
    }
    left[0]=s[1];left[1]=s[2];left[2]=s[0];
    right[0]=t[2];right[1]=t[0];right[2]=t[1];
    Wii::VectorArithmetic<2>(actual,left,right,3);
    const float expected[3]={s[1]*t[2],s[2]*t[0],s[0]*t[1]};
    for(unsigned i=0;i<3;++i) if(!Same(expected[i],actual[i])){
      std::printf("VCRS mismatch trial=%u lane=%u\\n",trial,i);return 1;
    }
  }
  std::puts("PASS: 40000 VCRS product comparisons including exceptional values");
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-cross-",dir=root) as d:
    cpp=Path(d)/"test.cpp";exe=Path(d)/"test";cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
