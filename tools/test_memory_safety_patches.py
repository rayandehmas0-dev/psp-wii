#!/usr/bin/env python3
"""Regression gate for Wii-specific memory-safety fixes."""
from pathlib import Path
import subprocess
import sys
import tempfile

if len(sys.argv) != 2:
    raise SystemExit("usage: test_memory_safety_patches.py SOURCE_DIR")

root = Path(sys.argv[1]).resolve()
ec = (root / "ext/libkirk/ec.c").read_text(encoding="utf-8")
gpu = (root / "GPU/GPUCommon.cpp").read_text(encoding="utf-8")

# Prove the pinned source itself contains the bounded copies and no old overrun.
assert "memcpy(outR, R + 1, sizeof(((ECDSA_SIG *)0)->r));" in ec
assert "memcpy(outS, S + 1, sizeof(((ECDSA_SIG *)0)->s));" in ec
assert "memcpy(outR,R+1,0x20)" not in ec
assert "memcpy(outS,S+1,0x20)" not in ec

# Prove v1 state restoration no longer reads sizeof(current) bytes from oldDL.
assert "dls[i] = DisplayList{};" in gpu
assert "memcpy(&dls[i], &oldDL, sizeof(DisplayList));" not in gpu
for field in (
    "id", "startpc", "pc", "stall", "state", "signal", "subIntrBase",
    "subIntrToken", "stackptr", "interrupted", "waitTicks",
    "interruptsEnabled", "pendingInterrupt", "started", "offsetAddr",
    "bboxResult",
):
    assert f"dls[i].{field} = oldDL.{field};" in gpu, field
assert "dls[i].stack[entry] = oldDL.stack[entry];" in gpu
print("PASS: exact pinned-source checks for ECDSA and legacy display-list bounds")

# ASan/UBSan fixture exercises the fixed copy lengths and the v1 field mapping.
cpp = r'''
#include <cassert>
#include <cstdint>
#include <cstring>

struct ECDSA_SIG { uint8_t r[0x14]; uint8_t s[0x14]; };

static void copySignature(uint8_t *outR, uint8_t *outS,
                          const uint8_t *R, const uint8_t *S) {
  std::memcpy(outR, R + 1, sizeof(((ECDSA_SIG *)0)->r));
  std::memcpy(outS, S + 1, sizeof(((ECDSA_SIG *)0)->s));
}

struct StackEntry { uint32_t pc, offsetAddr, baseAddr; };
struct State { uint32_t a, b; };
struct LegacyV1 {
  int id; uint32_t startpc, pc, stall; State state; int signal;
  int subIntrBase; uint16_t subIntrToken; StackEntry stack[32];
  int stackptr; bool interrupted; uint64_t waitTicks;
  bool interruptsEnabled, pendingInterrupt, started;
  uint32_t contextPtr, offsetAddr; bool bboxResult;
};
struct CurrentDL {
  int id; uint32_t startpc, pc, stall; State state; int signal;
  int subIntrBase; uint16_t subIntrToken; StackEntry stack[32];
  int stackptr; bool interrupted; uint64_t waitTicks;
  bool interruptsEnabled, pendingInterrupt, started;
  uint32_t context, offsetAddr; bool bboxResult;
  uint32_t stackAddr, padding;
};

static void restoreV1(CurrentDL &dst, const LegacyV1 &oldDL) {
  dst = CurrentDL{};
  dst.id = oldDL.id;
  dst.startpc = oldDL.startpc;
  dst.pc = oldDL.pc;
  dst.stall = oldDL.stall;
  dst.state = oldDL.state;
  dst.signal = oldDL.signal;
  dst.subIntrBase = oldDL.subIntrBase;
  dst.subIntrToken = oldDL.subIntrToken;
  for (unsigned entry = 0; entry < 32; ++entry)
    dst.stack[entry] = oldDL.stack[entry];
  dst.stackptr = oldDL.stackptr;
  dst.interrupted = oldDL.interrupted;
  dst.waitTicks = oldDL.waitTicks;
  dst.interruptsEnabled = oldDL.interruptsEnabled;
  dst.pendingInterrupt = oldDL.pendingInterrupt;
  dst.started = oldDL.started;
  dst.context = 0;
  dst.offsetAddr = oldDL.offsetAddr;
  dst.bboxResult = oldDL.bboxResult;
}

int main() {
  uint8_t R[21] = {}, S[21] = {};
  for (unsigned i = 0; i < 20; ++i) {
    R[i + 1] = uint8_t(i + 1);
    S[i + 1] = uint8_t(0x80 + i);
  }
  uint8_t guardedR[24], guardedS[24];
  std::memset(guardedR, 0xCD, sizeof(guardedR));
  std::memset(guardedS, 0xCD, sizeof(guardedS));
  copySignature(guardedR + 2, guardedS + 2, R, S);
  assert(guardedR[0] == 0xCD && guardedR[1] == 0xCD);
  assert(guardedR[22] == 0xCD && guardedR[23] == 0xCD);
  assert(guardedS[0] == 0xCD && guardedS[1] == 0xCD);
  assert(guardedS[22] == 0xCD && guardedS[23] == 0xCD);
  for (unsigned i = 0; i < 20; ++i) {
    assert(guardedR[i + 2] == R[i + 1]);
    assert(guardedS[i + 2] == S[i + 1]);
  }

  LegacyV1 oldDL{};
  oldDL.id = 7; oldDL.startpc = 0x08801000; oldDL.pc = 0x08802000;
  oldDL.stall = 0x08803000; oldDL.state = {11, 22}; oldDL.signal = 0x10;
  oldDL.subIntrBase = 4; oldDL.subIntrToken = 0x1234;
  for (unsigned i = 0; i < 32; ++i)
    oldDL.stack[i] = {0x1000u + i, 0x2000u + i, 0x3000u + i};
  oldDL.stackptr = 9; oldDL.interrupted = true;
  oldDL.waitTicks = 0x123456789ULL; oldDL.interruptsEnabled = true;
  oldDL.pendingInterrupt = true; oldDL.started = true;
  oldDL.contextPtr = 0xDEADBEEF; oldDL.offsetAddr = 0x44556677;
  oldDL.bboxResult = true;

  CurrentDL restored;
  std::memset(&restored, 0xA5, sizeof(restored));
  restoreV1(restored, oldDL);
  assert(restored.id == oldDL.id && restored.startpc == oldDL.startpc);
  assert(restored.pc == oldDL.pc && restored.stall == oldDL.stall);
  assert(restored.state.a == oldDL.state.a && restored.state.b == oldDL.state.b);
  assert(restored.signal == oldDL.signal);
  assert(restored.subIntrBase == oldDL.subIntrBase);
  assert(restored.subIntrToken == oldDL.subIntrToken);
  for (unsigned i = 0; i < 32; ++i) {
    assert(restored.stack[i].pc == oldDL.stack[i].pc);
    assert(restored.stack[i].offsetAddr == oldDL.stack[i].offsetAddr);
    assert(restored.stack[i].baseAddr == oldDL.stack[i].baseAddr);
  }
  assert(restored.stackptr == oldDL.stackptr);
  assert(restored.interrupted == oldDL.interrupted);
  assert(restored.waitTicks == oldDL.waitTicks);
  assert(restored.interruptsEnabled == oldDL.interruptsEnabled);
  assert(restored.pendingInterrupt == oldDL.pendingInterrupt);
  assert(restored.started == oldDL.started);
  assert(restored.context == 0);
  assert(restored.offsetAddr == oldDL.offsetAddr);
  assert(restored.bboxResult == oldDL.bboxResult);
  assert(restored.stackAddr == 0 && restored.padding == 0);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="wii-memory-safety-") as tmp:
    source = Path(tmp) / "memory_safety.cpp"
    binary = Path(tmp) / "memory_safety"
    source.write_text(cpp, encoding="utf-8")
    subprocess.run(
        [
            "g++", "-std=c++11", "-O1", "-g",
            "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
            "-fno-sanitize-recover=all", str(source), "-o", str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
print("PASS: ASan/UBSan ECDSA guards and legacy display-list field restoration")
