#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential test for matrix scalar multiply through guarded VMUL."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vmscl(MIPSOpcode op)")
end = source.index("\n\tvoid Int_Vmmov", start)
handler = source[start:end]
assert "alignas(8) float d[16]" in handler and "alignas(8) float s[16]" in handler
assert "alignas(8) float scale[4]" in handler
assert "Wii::VectorArithmetic<2>(&d[a * 4], &s[a * 4], scale, n)" in handler
assert "ReadMatrix(s, sz, vs)" in handler and "WriteMatrix(d, sz, vd)" in handler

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
  uint32_t seed=0x63d2a17bu;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  unsigned checked=0;
  for(unsigned trial=0;trial<12000;++trial){
    for(unsigned sizeIndex=0;sizeIndex<3;++sizeIndex){
      const unsigned n=sizeIndex+2;
      alignas(8) float s[16]={},actual[16]={},expected[16]={},scale[4]={};
      uint32_t sb=trial<128?special[trial%10]:random();
      if(trial>=128 && (trial&7)!=0) sb=(sb&0x807fffffu)|(((sb>>24)%254+1)<<23);
      const float scalar=Float(sb);
      for(unsigned i=0;i<16;++i){
        uint32_t bits=trial<128?special[(trial+i*3)%10]:random();
        if(trial>=128 && (trial&7)!=0) bits=(bits&0x807fffffu)|(((bits>>24)%254+1)<<23);
        s[i]=Float(bits);
      }
      for(unsigned i=0;i<4;++i) scale[i]=scalar;
      for(unsigned row=0;row<n;++row){
        for(unsigned col=0;col<n;++col) expected[row*4+col]=s[row*4+col]*scalar;
        Wii::VectorArithmetic<2>(&actual[row*4],&s[row*4],scale,n);
      }
      for(unsigned row=0;row<n;++row) for(unsigned col=0;col<n;++col)
        if(!Same(expected[row*4+col],actual[row*4+col])){
          std::printf("VMSCL mismatch trial=%u n=%u row=%u col=%u\\n",trial,n,row,col);return 1;
        }
      ++checked;
    }
  }
  std::printf("PASS: %u VMSCL matrix scaling comparisons, including exceptional inputs\\n",checked);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-matrix-scale-",dir=root) as d:
    cpp=Path(d)/"test.cpp";exe=Path(d)/"test";cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
