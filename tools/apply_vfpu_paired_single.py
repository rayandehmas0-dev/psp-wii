#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install exact-fallback Broadway paired-single VFPU arithmetic helpers."""
from pathlib import Path
import shutil
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_vfpu_paired_single.py UPSTREAM_SOURCE_DIR")
    source = Path(sys.argv[1]).resolve()
    repo_root = Path(__file__).resolve().parent.parent
    origin = repo_root / "Wii/VectorArithmetic.h"
    destination = source / "Wii/VectorArithmetic.h"
    if not origin.is_file():
        raise SystemExit(f"Missing paired-single implementation: {origin}")
    data = origin.read_bytes()
    if destination.is_file() and destination.read_bytes() == data:
        print("Self-tested paired-single VFPU implementation already installed")
    else:
        if not destination.is_file():
            raise SystemExit(f"Expected upstream VFPU helper is missing: {destination}")
        old = destination.read_text(encoding="utf-8")
        required = (
            "void VectorArithmetic(float *d,const float *s,const float *t,unsigned n)",
            'mfspr %0,912',
            'WII_PS_BINARY("ps_add")',
            'WII_PS_BINARY("ps_sub")',
            'WII_PS_BINARY("ps_mul")',
            "for(;i<n;++i)",
        )
        if not all(token in old for token in required):
            raise SystemExit("Upstream VFPU helper changed; refusing an unverified replacement")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, destination)
        print("Installed independently self-tested Broadway paired-single VFPU operations")

    # Route VMIN/VMAX through guarded paired-single selection while
    # preserving the upstream bit ordering for NaN/Infinity and signed zero.
    vfpu = source / "Core/MIPS/MIPSIntVFPU.cpp"
    text = vfpu.read_text(encoding="utf-8")
    minmax_start = text.find("\\tvoid Int_Vminmax(MIPSOpcode op) {")
    if minmax_start < 0:
        minmax_start = text.find("void Int_Vminmax(MIPSOpcode op) {")
    minmax_end = text.find("\\n\\t// This doesn't quite pass all the tests", minmax_start)
    minmax_replacement = """void Int_Vminmax(MIPSOpcode op) {
        int vt = _VT;
        int vs = _VS;
        int vd = _VD;
        int cond = op & 15;
        VectorSize sz = GetVecSize(op);
        int numElements = GetNumVectorElements(sz);
        float s[4], t[4], d[4];
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        ReadVector(t, sz, vt);
        ApplySwizzleT(t, sz);
        switch ((op >> 23) & 3) {
        case 2: Wii::VectorMinMax<0>(d, s, t, numElements); break; // vmin
        case 3: Wii::VectorMinMax<1>(d, s, t, numElements); break; // vmax
        default:
            _dbg_assert_msg_(CPU,0,"unknown min/max op %d", cond);
            PC += 4;
            EatPrefixes();
            return;
        }
        ApplyPrefixD(d, sz);
        WriteVector(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    if minmax_start < 0 or minmax_end < 0:
        if "Wii::VectorMinMax<0>" not in text or "Wii::VectorMinMax<1>" not in text:
            raise SystemExit("Could not isolate the upstream Int_Vminmax function")
    elif "Wii::VectorMinMax<0>" not in text[minmax_start:minmax_end]:
        text = text[:minmax_start] + minmax_replacement + text[minmax_end:]
        vfpu.write_text(text, encoding="utf-8")
        print("Enabled guarded paired-single VMIN/VMAX with exact reference fallback")
    else:
        print("Guarded paired-single VMIN/VMAX already installed")

    # Route VSCL through the same validated paired-single multiply helper.
    # Keep the upstream T-prefix rule before broadcasting the scalar.
    text = vfpu.read_text(encoding="utf-8")
    vscl_start = text.find("\\tvoid Int_VScl(MIPSOpcode op)")
    if vscl_start < 0:
        vscl_start = text.find("void Int_VScl(MIPSOpcode op) {")
    vscl_end = text.find("\\n\\tvoid Int_Vrnds", vscl_start)
    vscl_replacement = """void Int_VScl(MIPSOpcode op) {
        float s[4];
        float d[4];
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        VectorSize sz = GetVecSize(op);
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        float scale = V(vt);
        if (currentMIPS->vfpuCtrl[VFPU_CTRL_TPREFIX] != 0xE4)
            ApplySwizzleT(&scale, V_Single);
        const unsigned count = GetNumVectorElements(sz);
        const float t[4] = {scale, scale, scale, scale};
        Wii::VectorArithmetic<2>(d, s, t, count);
        ApplyPrefixD(d, sz);
        WriteVector(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    if vscl_start < 0 or vscl_end < 0:
        if "Wii::VectorArithmetic<2>(d, s, t, count)" not in text:
            raise SystemExit("Could not isolate upstream Int_VScl handler")
    elif "Wii::VectorArithmetic<2>(d, s, t, count)" not in text[vscl_start:vscl_end]:
        text = text[:vscl_start] + vscl_replacement + text[vscl_end:]
        vfpu.write_text(text, encoding="utf-8")
        print("Enabled guarded paired-single VSCL multiply with original prefix semantics")
    else:
        print("Guarded paired-single VSCL already installed")

    # Install the host-side differential test into the pinned source tree,
    # because the CI test loop runs from that tree rather than the overlay repo.
    test_origin = repo_root / "Wii/tests/TestVectorMinMax.py"
    test_destination = source / "Wii/tests/TestVectorMinMax.py"
    if not test_origin.is_file():
        raise SystemExit(f"Missing VMIN/VMAX regression test: {test_origin}")
    test_destination.parent.mkdir(parents=True, exist_ok=True)
    test_data = test_origin.read_bytes()
    if test_destination.exists():
        if test_destination.read_bytes() != test_data:
            raise SystemExit(f"Refusing to overwrite different test file: {test_destination}")
    else:
        shutil.copyfile(test_origin, test_destination)
        print("Installed VMIN/VMAX differential regression test")

    scale_test_origin = repo_root / "Wii/tests/TestVectorScale.py"
    scale_test_destination = source / "Wii/tests/TestVectorScale.py"
    if not scale_test_origin.is_file():
        raise SystemExit(f"Missing VSCL differential test: {scale_test_origin}")
    if scale_test_destination.exists():
        if scale_test_destination.read_bytes() != scale_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {scale_test_destination}")
    else:
        shutil.copyfile(scale_test_origin, scale_test_destination)
        print("Installed VSCL differential regression test")

    cmake = source / "Wii/Build.cmake"
    text = cmake.read_text(encoding="utf-8")
    old_option = 'option(WII_PAIRED_SINGLE "Experimental paired-single VFPU arithmetic" OFF)'
    new_option = 'option(WII_PAIRED_SINGLE "Self-tested paired-single VFPU arithmetic" ON)'
    if old_option in text:
        if text.count(old_option) != 1:
            raise SystemExit("Expected exactly one paired-single CMake option")
        text = text.replace(old_option, new_option, 1)
        cmake.write_text(text, encoding="utf-8")
        print("Enabled the self-tested paired-single VFPU option by default")
    elif new_option not in text:
        raise SystemExit("Unrecognized Wii paired-single CMake option")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
