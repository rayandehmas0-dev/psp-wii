#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential test for VDET paired products and scalar subtraction."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "Core/MIPS/MIPSIntVFPU.cpp").read_text(encoding="utf-8")
start = source.index("void Int_Vdet(MIPSOpcode op)")
end = source.index("\n\tvoid Int_Vcmov", start)
handler = source[start:end]
assert "Wii::VectorDeterminant(s, t)" in handler
assert "ApplySwizzleS(s, sz)" in handler and "ReadVector(t, sz, vt)" in handler
assert "ApplyPrefixD(d, sz)" in handler and "WriteVector(d, V_Single, vd)" in handler
assert "ApplySwizzleT(t, sz)" not in handler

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
  uint32_t seed=0xd17e45a3u;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0u,0x80000000u,1u,0x807fffffu,0x7f800000u,0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  for(unsigned trial=0;trial<60000;++trial){
    alignas(8) float s[2],t[2];
    for(unsigned i=0;i<2;++i){
      uint32_t a=trial<128?special[(trial+i*3)%10]:random();
      uint32_t b=trial<128?special[(trial*7+i+2)%10]:random();
      if(trial>=128 && (trial&7)!=0){a=(a&0x807fffffu)|(((a>>24)%254+1)<<23);b=(b&0x807fffffu)|(((b>>24)%254+1)<<23);}
      s[i]=Float(a);t[i]=Float(b);
    }
    const float expected=s[0]*t[1]-s[1]*t[0];
    const float actual=Wii::VectorDeterminant(s,t);
    if(!Same(expected,actual)){std::printf("VDET mismatch %u\\n",trial);return 1;}
  }
  std::puts("PASS: 60000 VDET comparisons incl exceptional IEEE values");
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-det-",dir=root) as d:
    cpp=Path(d)/"test.cpp";exe=Path(d)/"test";cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
