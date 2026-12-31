#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install exact-fallback Broadway paired-single VFPU arithmetic helpers."""
from pathlib import Path
import shutil
import sys


def replace_handler(text: str, start_token: str, end_token: str,
                    replacement: str, completion_marker: str) -> str:
    start = text.find(start_token)
    if start < 0:
        raise SystemExit(f"Could not find handler start: {start_token}")
    end = text.find(end_token, start + len(start_token))
    if end < 0:
        raise SystemExit(f"Could not find handler end: {end_token}")
    current = text[start:end]
    if completion_marker in current:
        return text
    return text[:start] + replacement + text[end:]


def align_handler_locals(text: str, start_token: str, end_token: str,
                         replacements: tuple[tuple[str, str], ...]) -> str:
    start = text.find(start_token)
    if start < 0:
        raise SystemExit(f"Could not find handler start for alignment: {start_token}")
    end = text.find(end_token, start + len(start_token))
    if end < 0:
        raise SystemExit(f"Could not find handler end for alignment: {end_token}")
    region = text[start:end]
    for old, new in replacements:
        if old in region:
            region = region.replace(old, new, 1)
        elif new not in region:
            raise SystemExit(f"Unexpected local declaration in {start_token}: {old}")
    return text[:start] + region + text[end:]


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
    minmax_start = text.find("\tvoid Int_Vminmax(MIPSOpcode op) {")
    if minmax_start < 0:
        minmax_start = text.find("void Int_Vminmax(MIPSOpcode op) {")
    minmax_end = text.find("\n\t// This doesn't quite pass all the tests", minmax_start)
    minmax_replacement = """void Int_Vminmax(MIPSOpcode op) {
        int vt = _VT;
        int vs = _VS;
        int vd = _VD;
        int cond = op & 15;
        VectorSize sz = GetVecSize(op);
        int numElements = GetNumVectorElements(sz);
        alignas(8) float s[4], t[4], d[4];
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
    vscl_start = text.find("\tvoid Int_VScl(MIPSOpcode op)")
    if vscl_start < 0:
        vscl_start = text.find("void Int_VScl(MIPSOpcode op) {")
    vscl_end = text.find("\n\tvoid Int_Vrnds", vscl_start)
    vscl_replacement = """void Int_VScl(MIPSOpcode op) {
        alignas(8) float s[4];
        alignas(8) float d[4];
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
        alignas(8) const float t[4] = {scale, scale, scale, scale};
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

    # Paired-single quantized loads/stores require predictable aligned scratch.
    text = vfpu.read_text(encoding="utf-8")
    text = align_handler_locals(text, "void Int_VecDo3(MIPSOpcode op)",
        "\n\tvoid Int_CrossQuat", (
            ("float s[4];", "alignas(8) float s[4];"),
            ("float t[4];", "alignas(8) float t[4];"),
            ("float d[4];", "alignas(8) float d[4];"),
        ))
    vfpu.write_text(text, encoding="utf-8")

    # Accelerate the multiply terms of VDOT and VHDP while preserving the
    # original ordered scalar accumulation and all prefix/writeback handling.
    text = vfpu.read_text(encoding="utf-8")
    dot_replacement = """\tvoid Int_VDot(MIPSOpcode op) {
        alignas(8) float s[4], t[4];
        float d;
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        VectorSize sz = GetVecSize(op);
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        ReadVector(t, sz, vt);
        ApplySwizzleT(t, sz);
        const unsigned n = GetNumVectorElements(sz);
        d = Wii::VectorDotProduct(s, t, n);
        ApplyPrefixD(&d, V_Single);
        WriteVector(&d, V_Single, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "\tvoid Int_VDot(MIPSOpcode op)",
        "\n\tvoid Int_VHdp", dot_replacement, "Wii::VectorDotProduct")
    hdp_replacement = """\tvoid Int_VHdp(MIPSOpcode op) {
        alignas(8) float s[4], t[4];
        float d;
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        VectorSize sz = GetVecSize(op);
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        ReadVector(t, sz, vt);
        ApplySwizzleT(t, sz);
        const unsigned n = GetNumVectorElements(sz);
        d = Wii::VectorHorizontalDotProduct(s, t, n);
        d = my_isnan(d) ? fabsf(d) : d;
        ApplyPrefixD(&d, V_Single);
        WriteVector(&d, V_Single, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "\tvoid Int_VHdp(MIPSOpcode op)",
        "\n\tvoid Int_Vbfy", hdp_replacement, "Wii::VectorHorizontalDotProduct")
    vfpu.write_text(text, encoding="utf-8")

    # VBFY has independent add/sub lanes, so it can use the validated
    # paired-single helpers without regrouping a reduction or changing order.
    text = vfpu.read_text(encoding="utf-8")
    vbfy_replacement = """void Int_Vbfy(MIPSOpcode op) {
        alignas(8) float s[4];
        alignas(8) float d[4];
        int vd = _VD;
        int vs = _VS;
        VectorSize sz = GetVecSize(op);
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        const unsigned n = GetNumVectorElements(sz);
        Wii::VectorButterfly(d, s, n, (op & 0x10000) != 0);
        ApplyPrefixD(d, sz);
        WriteVector(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vbfy(MIPSOpcode op)",
        "\n\tvoid Int_Vsrt1", vbfy_replacement, "Wii::VectorButterfly")
    vfpu.write_text(text, encoding="utf-8")

    # VMMUL batches only the independent products; the interpreter's
    # left-to-right accumulation order for each matrix element is retained.
    text = vfpu.read_text(encoding="utf-8")
    vmmul_replacement = """void Int_Vmmul(MIPSOpcode op) {
        alignas(8) float s[16];
        alignas(8) float t[16];
        alignas(8) float d[16];
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        MatrixSize sz = GetMtxSize(op);
        const unsigned n = GetMatrixSide(sz);
        ReadMatrix(s, sz, vs);
        ReadMatrix(t, sz, vt);
        Wii::VectorMatrixMultiply(d, s, t, n);
        WriteMatrix(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vmmul(MIPSOpcode op)",
        "\n\tvoid Int_Vmscl", vmmul_replacement, "Wii::VectorMatrixMultiply(d, s, t, n)")
    vfpu.write_text(text, encoding="utf-8")

    # VMSCL is a row-wise elementwise multiply; no matrix accumulation is
    # regrouped, and each row is eligible for the validated VMUL pair path.
    text = vfpu.read_text(encoding="utf-8")
    vmscl_replacement = """void Int_Vmscl(MIPSOpcode op) {
        alignas(8) float d[16];
        alignas(8) float s[16];
        alignas(8) float t[1];
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        MatrixSize sz = GetMtxSize(op);
        const unsigned n = GetMatrixSide(sz);
        ReadMatrix(s, sz, vs);
        ReadVector(t, V_Single, vt);
        alignas(8) float scale[4] = {t[0], t[0], t[0], t[0]};
        for (unsigned a = 0; a < n; ++a)
            Wii::VectorArithmetic<2>(&d[a * 4], &s[a * 4], scale, n);
        WriteMatrix(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vmscl(MIPSOpcode op)",
        "\n\tvoid Int_Vmmov", vmscl_replacement, "Wii::VectorArithmetic<2>(&d[a * 4]")
    vfpu.write_text(text, encoding="utf-8")

    # VCRS has three independent products and no swizzles; preserve its
    # existing destination prefix behavior while batching two multiplies.
    text = vfpu.read_text(encoding="utf-8")
    vcrs_replacement = """void Int_Vcrs(MIPSOpcode op) {
        // Half a cross product: only the three products are produced.
        alignas(8) float s[4], t[4], d[4];
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        VectorSize sz = GetVecSize(op);
        if (sz != V_Triple)
            _dbg_assert_msg_(CPU,0,"Trying to interpret instruction that can't be interpreted");
        ReadVector(s, sz, vs);
        ReadVector(t, sz, vt);
        alignas(8) float left[4] = {s[1], s[2], s[0], 0.0f};
        alignas(8) float right[4] = {t[2], t[0], t[1], 0.0f};
        Wii::VectorArithmetic<2>(d, left, right, 3);
        ApplyPrefixD(d, sz);
        WriteVector(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vcrs(MIPSOpcode op)",
        "\n\tvoid Int_Vdet", vcrs_replacement, "Wii::VectorArithmetic<2>(d, left, right, 3)")
    # VDET batches only the two independent products. Continue using the
    # in-memory source so the preceding VCRS replacement is not discarded.
    vdet_replacement = """void Int_Vdet(MIPSOpcode op) {
        alignas(8) float s[4], t[4];
        alignas(8) float d[4] = {};
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        VectorSize sz = GetVecSize(op);
        if (sz != V_Pair)
            _dbg_assert_msg_(CPU,0,"Trying to interpret instruction that can't be interpreted");
        ReadVector(s, sz, vs);
        ApplySwizzleS(s, sz);
        ReadVector(t, sz, vt);
        d[0] = Wii::VectorDeterminant(s, t);
        ApplyPrefixD(d, sz);
        WriteVector(d, V_Single, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vdet(MIPSOpcode op)",
        "\n\tvoid Int_Vfad", vdet_replacement, "Wii::VectorDeterminant(s, t)")
    # VTFM2/3/4 batches independent row products while preserving the
    # upstream ordinary/homogeneous accumulation rules and matrix stride.
    # Continue with the same in-memory text to preserve the VCRS/VDET edits.
    vtfm_replacement = """void Int_Vtfm(MIPSOpcode op) {
        int vd = _VD;
        int vs = _VS;
        int vt = _VT;
        int ins = (op >> 23) & 7;
        VectorSize sz = GetVecSize(op);
        MatrixSize msz = GetMtxSize(op);
        int n = GetNumVectorElements(sz);
        bool homogenous = false;
        if (n == ins) {
            n++;
            sz = (VectorSize)((int)(sz) + 1);
            msz = (MatrixSize)((int)(msz) + 1);
            homogenous = true;
        }
        alignas(8) float s[16];
        alignas(8) float t[4];
        alignas(8) float d[4];
        ReadMatrix(s, msz, vs);
        ReadVector(t, sz, vt);
        if (homogenous || n == ins + 1) {
            Wii::VectorMatrixTransform(d, s, t, unsigned(n), homogenous);
        } else {
            Reporting::ReportMessage("Trying to interpret instruction that can't be interpreted (BADVTFM)");
            _dbg_assert_msg_(CPU,0,"Trying to interpret instruction that can't be interpreted (BADVTFM)");
            for (int i = 0; i < n; i++)
                d[i] = 0.0f;
        }
        WriteVector(d, sz, vd);
        PC += 4;
        EatPrefixes();
    }
"""
    text = replace_handler(text, "void Int_Vtfm(MIPSOpcode op)",
        "\n\tvoid Int_SV", vtfm_replacement, "Wii::VectorMatrixTransform(d, s, t")
    vfpu.write_text(text, encoding="utf-8")

    vfpu.write_text(text, encoding="utf-8")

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

    dot_test_origin = repo_root / "Wii/tests/TestVectorDot.py"
    dot_test_destination = source / "Wii/tests/TestVectorDot.py"
    if not dot_test_origin.is_file():
        raise SystemExit(f"Missing VDOT/VHDP differential test: {dot_test_origin}")
    if dot_test_destination.exists():
        if dot_test_destination.read_bytes() != dot_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {dot_test_destination}")
    else:
        shutil.copyfile(dot_test_origin, dot_test_destination)
        print("Installed VDOT/VHDP differential regression test")

    butterfly_test_origin = repo_root / "Wii/tests/TestVectorButterfly.py"
    butterfly_test_destination = source / "Wii/tests/TestVectorButterfly.py"
    if not butterfly_test_origin.is_file():
        raise SystemExit(f"Missing VBFY differential test: {butterfly_test_origin}")
    if butterfly_test_destination.exists():
        if butterfly_test_destination.read_bytes() != butterfly_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {butterfly_test_destination}")
    else:
        shutil.copyfile(butterfly_test_origin, butterfly_test_destination)
        print("Installed VBFY differential regression test")

    transform_test_origin = repo_root / "Wii/tests/TestVectorTransform.py"
    transform_test_destination = source / "Wii/tests/TestVectorTransform.py"
    if not transform_test_origin.is_file():
        raise SystemExit(f"Missing VTFM differential test: {transform_test_origin}")
    if transform_test_destination.exists():
        if transform_test_destination.read_bytes() != transform_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {transform_test_destination}")
    else:
        shutil.copyfile(transform_test_origin, transform_test_destination)
        print("Installed VTFM matrix-transform differential test")

    determinant_test_origin = repo_root / "Wii/tests/TestVectorDeterminant.py"
    determinant_test_destination = source / "Wii/tests/TestVectorDeterminant.py"
    if not determinant_test_origin.is_file():
        raise SystemExit(f"Missing VDET differential test: {determinant_test_origin}")
    if determinant_test_destination.exists():
        if determinant_test_destination.read_bytes() != determinant_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {determinant_test_destination}")
    else:
        shutil.copyfile(determinant_test_origin, determinant_test_destination)
        print("Installed VDET determinant differential test")

    matrix_multiply_test_origin = repo_root / "Wii/tests/TestVectorMatrixMultiply.py"
    matrix_multiply_test_destination = source / "Wii/tests/TestVectorMatrixMultiply.py"
    if not matrix_multiply_test_origin.is_file():
        raise SystemExit(f"Missing VMMUL differential test: {matrix_multiply_test_origin}")
    if matrix_multiply_test_destination.exists():
        if matrix_multiply_test_destination.read_bytes() != matrix_multiply_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {matrix_multiply_test_destination}")
    else:
        shutil.copyfile(matrix_multiply_test_origin, matrix_multiply_test_destination)
        print("Installed VMMUL matrix-multiply differential test")

    matrix_scale_test_origin = repo_root / "Wii/tests/TestVectorMatrixScale.py"
    matrix_scale_test_destination = source / "Wii/tests/TestVectorMatrixScale.py"
    if not matrix_scale_test_origin.is_file():
        raise SystemExit(f"Missing VMSCL differential test: {matrix_scale_test_origin}")
    if matrix_scale_test_destination.exists():
        if matrix_scale_test_destination.read_bytes() != matrix_scale_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {matrix_scale_test_destination}")
    else:
        shutil.copyfile(matrix_scale_test_origin, matrix_scale_test_destination)
        print("Installed VMSCL matrix-scale differential test")

    cross_test_origin = repo_root / "Wii/tests/TestVectorCross.py"
    cross_test_destination = source / "Wii/tests/TestVectorCross.py"
    if not cross_test_origin.is_file():
        raise SystemExit(f"Missing VCRS differential test: {cross_test_origin}")
    if cross_test_destination.exists():
        if cross_test_destination.read_bytes() != cross_test_origin.read_bytes():
            raise SystemExit(f"Refusing to overwrite different test file: {cross_test_destination}")
    else:
        shutil.copyfile(cross_test_origin, cross_test_destination)
        print("Installed VCRS differential test")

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
