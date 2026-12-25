#!/usr/bin/env python3
"""Static feasibility audit for the pinned PPSSPP4Wii Wii target.

This is a source-configuration audit only. It does not benchmark or execute a Wii.
Usage: python3 tools/audit_wii_backend.py /path/to/PPSSPP4Wii
"""
from pathlib import Path
import re
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: audit_wii_backend.py SOURCE_DIR")

root = Path(sys.argv[1]).resolve()
required = [
    "Core/MIPS/MIPS.cpp",
    "Wii/Main.cpp",
    "Wii/Sources.cmake",
    "Wii/Build.cmake",
    "Wii/Perf.cpp",
    "Wii/GXRender.cpp",
]
for name in required:
    if not (root / name).is_file():
        raise SystemExit(f"FAIL: required source file missing: {name}")

mips = (root / "Core/MIPS/MIPS.cpp").read_text(encoding="utf-8")
main = (root / "Wii/Main.cpp").read_text(encoding="utf-8")
sources = (root / "Wii/Sources.cmake").read_text(encoding="utf-8")
perf = (root / "Wii/Perf.cpp").read_text(encoding="utf-8")
gx = (root / "Wii/GXRender.cpp").read_text(encoding="utf-8")

checks = {
    "MIPS init forces interpreter": "PSP_CoreParameter().cpuCore = CPUCore::INTERPRETER;" in mips,
    "MIPS update forces interpreter": "PSP_CoreParameter().cpuCore=CPUCore::INTERPRETER;" in mips,
    "Wii startup selects interpreter": "g_Config.iCpuCore = static_cast<int>(CPUCore::INTERPRETER);" in main,
    "Wii startup selects software renderer": "g_Config.bSoftwareRendering = true;" in main,
    "Wii target compiles MIPS interpreter": "Core/MIPS/MIPSInt.cpp" in sources,
    "Wii target compiles VFPU interpreter": "Core/MIPS/MIPSIntVFPU.cpp" in sources,
    "performance snapshot has FPS/SPEED/CPU/GE": all(
        token in perf for token in ("snapshot.fps", "snapshot.speed", "snapshot.cpu", "snapshot.ge")
    ),
    "GX path contains actual GX calls": "GX_Begin(" in gx and "GX_CopyTex(" in gx,
}
for label, passed in checks.items():
    print(f"{'PASS' if passed else 'FAIL'}: {label}")
if not all(checks.values()):
    raise SystemExit(1)

mips_units = re.findall(r"^\s+(Core/MIPS/[^\s]+\.cpp)\s*$", sources, re.MULTILINE)
jit_units = [p for p in mips_units if re.search(r"(jit|dynarec|recompil)", p, re.IGNORECASE)]
print(f"INFO: Wii target lists {len(mips_units)} Core/MIPS translation units.")
if jit_units:
    print("INFO: possible JIT/recompiler translation units:", ", ".join(jit_units))
else:
    print("BLOCKER: no JIT/Dynarec/recompiler translation unit is listed in the Wii target.")
print("INFO: performance instrumentation already exposes FPS, emulated SPEED, CPU/HLE and GE percentages.")
print("LIMIT: this audit does not prove runtime FPS, renderer correctness, or real-Wii stability.")
