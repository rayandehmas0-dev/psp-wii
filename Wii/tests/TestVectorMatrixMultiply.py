#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential VMMUL test for guarded products and ordered accumulation."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vmmul(MIPSOpcode op)")
end = source.index("\n\tvoid Int_Vmscl", start)
handler = source[start:end]
assert "Wii::VectorMatrixMultiply(d, s, t, n)" in handler
assert "alignas(8) float s[16]" in handler and "alignas(8) float t[16]" in handler
assert "ReadMatrix(s, sz, vs)" in handler and "ReadMatrix(t, sz, vt)" in handler
assert "WriteMatrix(d, sz, vd)" in handler
assert "PC += 4" in handler and "EatPrefixes()" in handler

code = r'''
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "Wii/VectorArithmetic.h"
static uint32_t Bits(float v){uint32_t b;std::memcpy(&b,&v,4);return b;}
static float Float(uint32_t b){float v;std::memcpy(&v,&b,4);return v;}
static bool Same(float a,float b){if(std::isnan(a)&&std::isnan(b))return true;return Bits(a)==Bits(b);}
static void Ref(float*d,const float*s,const float*t,unsigned n){
  for(unsigned row=0;row<n;++row)for(unsigned col=0;col<n;++col){
    float sum=0.0f;
    for(unsigned k=0;k<n;++k)sum+=s[col*4+k]*t[row*4+k];
    d[row*4+col]=sum;
  }
}
int main(){
  uint32_t seed=0x71c5a2e9u;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  unsigned checked=0;
  for(unsigned trial=0;trial<18000;++trial){
    for(unsigned n=2;n<=4;++n){
      alignas(8) float s[16]={},t[16]={},actual[16]={},expected[16]={};
      for(unsigned i=0;i<16;++i){
        uint32_t a=trial<128?special[(trial+i*3)%10]:random();
        uint32_t b=trial<128?special[(trial*7+i+2)%10]:random();
        if(trial>=128 && (trial&7)!=0){
          a=(a&0x807fffffu)|(((a>>24)%254+1)<<23);
          b=(b&0x807fffffu)|(((b>>24)%254+1)<<23);
        }
        s[i]=Float(a);t[i]=Float(b);
      }
      Ref(expected,s,t,n);
      Wii::VectorMatrixMultiply(actual,s,t,n);
      for(unsigned row=0;row<n;++row)for(unsigned col=0;col<n;++col){
        const unsigned i=row*4+col;
        if(!Same(expected[i],actual[i])){
          std::printf("VMMUL mismatch trial=%u n=%u row=%u col=%u exp=%08x got=%08x\\n",
              trial,n,row,col,Bits(expected[i]),Bits(actual[i]));return 1;
        }
      }
      ++checked;
    }
  }
  std::printf("PASS: %u VMMUL matrix comparisons across 2x2, 3x3, 4x4 and exceptional values\\n",checked);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-matrix-multiply-",dir=root) as d:
    cpp=Path(d)/"test.cpp";exe=Path(d)/"test";cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
