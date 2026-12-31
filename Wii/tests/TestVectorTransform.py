#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential host tests for VTFM2/3/4 matrix-vector arithmetic."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vtfm(MIPSOpcode op)")
end = source.index("\n\tvoid Int_SV", start)
handler = source[start:end]
for fragment in (
    "int ins = (op >> 23) & 7", "if (n == ins)",
    "homogenous = true", "ReadMatrix(s, msz, vs)",
    "ReadVector(t, sz, vt)",
    "Wii::VectorMatrixTransform(d, s, t, unsigned(n), homogenous)",
    "WriteVector(d, sz, vd)", "PC += 4", "EatPrefixes()",
):
    assert fragment in handler, fragment
assert "ApplyPrefix" not in handler and "ApplySwizzle" not in handler

code = r'''
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include "Wii/VectorArithmetic.h"
static uint32_t Bits(float v){uint32_t b;std::memcpy(&b,&v,4);return b;}
static float Float(uint32_t b){float v;std::memcpy(&v,&b,4);return v;}
static bool Same(float a,float b){if(std::isnan(a)&&std::isnan(b))return true;return Bits(a)==Bits(b);}
static void Ref(float*d,const float*m,const float*v,unsigned n,bool h){
  for(unsigned row=0;row<n;++row){
    if(h){
      d[row]=0.0f;
      for(unsigned k=0;k<n;++k)
        d[row]+=(k==n-1)?m[row*4+k]:(m[row*4+k]*v[k]);
    } else {
      d[row]=m[row*4]*v[0];
      for(unsigned k=1;k<n;++k)d[row]+=m[row*4+k]*v[k];
    }
  }
}
int main(){
  uint32_t seed=0x71f2c5a9u;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  unsigned checked=0;
  for(unsigned trial=0;trial<24000;++trial){
    for(unsigned n=1;n<=4;++n){
      for(unsigned hi=0;hi<2;++hi){
        if(hi && n==1) continue;
        alignas(8) float m[16]={},v[4]={},actual[4]={},expected[4]={};
        for(unsigned i=0;i<16;++i){
          uint32_t bits=trial<128?special[(trial+i*3)%10]:random();
          if(trial>=128 && (trial&7)!=0) bits=(bits&0x807fffffu)|(((bits>>24)%254+1)<<23);
          m[i]=Float(bits);
        }
        for(unsigned i=0;i<4;++i){
          uint32_t bits=trial<128?special[(trial*7+i+2)%10]:random();
          if(trial>=128 && (trial&7)!=0) bits=(bits&0x807fffffu)|(((bits>>24)%254+1)<<23);
          v[i]=Float(bits);
        }
        Ref(expected,m,v,n,hi!=0);
        Wii::VectorMatrixTransform(actual,m,v,n,hi!=0);
        for(unsigned i=0;i<n;++i) if(!Same(expected[i],actual[i])){
          std::printf("VTFM mismatch trial=%u n=%u homogeneous=%u row=%u exp=%08x got=%08x\\n",
            trial,n,hi,i,Bits(expected[i]),Bits(actual[i]));return 1;
        }
        ++checked;
      }
    }
  }
  std::printf("PASS: %u VTFM matrix-vector comparisons across normal/homogeneous sizes 1..4\\n",checked);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-transform-",dir=root) as d:
    cpp=Path(d)/"test.cpp";exe=Path(d)/"test";cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
