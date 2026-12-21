#!/usr/bin/env python3
"""Apply deterministic Wii-specific source and hot-path patches."""
from pathlib import Path
import sys

OLD = """# Optimize the interpreter and pixel loops for speed without changing IEEE
# arithmetic or guest memory ordering. Keep the remaining core size-oriented.
set_source_files_properties(
  Core/MIPS/MIPS.cpp Core/MIPS/MIPSInt.cpp Core/MIPS/MIPSIntVFPU.cpp
  Core/MIPS/MIPSTables.cpp GPU/Software/Rasterizer.cpp
  GPU/Software/Sampler.cpp GPU/Software/TransformUnit.cpp
  PROPERTIES COMPILE_FLAGS "-O3")
"""

NEW = """# Optimize hot CPU dispatch, guest-memory, GE, vertex, and rasterizer paths.
# Keep IEEE arithmetic and guest memory ordering unchanged; keep other code size-oriented.
set_source_files_properties(
  Core/MIPS/MIPS.cpp Core/MIPS/MIPSInt.cpp Core/MIPS/MIPSIntVFPU.cpp
  Core/MIPS/MIPSTables.cpp Core/MemMapFunctions.cpp Core/CoreTiming.cpp
  Core/HLE/sceGe.cpp GPU/Common/DrawEngineCommon.cpp
  GPU/Common/VertexDecoderCommon.cpp GPU/Software/Clipper.cpp
  GPU/Software/Lighting.cpp GPU/Software/Rasterizer.cpp
  GPU/Software/Sampler.cpp GPU/Software/TransformUnit.cpp
  PROPERTIES COMPILE_FLAGS "-O3")
"""

def patch_texture_scaler(root: Path) -> None:
    path = root / "GPU/Common/TextureScalerCommon.cpp"
    source = path.read_text(encoding="utf-8")
    if "#include <functional>" in source:
        print("TextureScalerCommon.cpp already includes <functional>")
        return
    anchor = "#include <cstring>\n"
    count = source.count(anchor)
    if count != 1:
        raise SystemExit(
            f"Expected exactly one <cstring> include in {path}; found {count}"
        )
    path.write_text(
        source.replace(anchor, anchor + "#include <functional>\n", 1),
        encoding="utf-8",
    )
    print("Added the required <functional> header to GPU/Common/TextureScalerCommon.cpp")

def replace_exact(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    if new in source and old not in source:
        print(f"{label} already patched")
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected exactly one target for {label} in {path}; found {count}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
    print(f"Applied {label}")


def patch_ecdsa_output_overrun(root: Path) -> None:
    path = root / "ext/libkirk/ec.c"
    old = """  memcpy(outR,R+1,0x20);
  memcpy(outS,S+1,0x20);"""
    new = """  // ECDSA_SIG stores 20-byte R and S fields; R and S each hold
  // one leading zero plus exactly 20 payload bytes.
  memcpy(outR, R + 1, sizeof(((ECDSA_SIG *)0)->r));
  memcpy(outS, S + 1, sizeof(((ECDSA_SIG *)0)->s));"""
    replace_exact(path, old, new, "20-byte KIRK ECDSA output bounds")


def patch_legacy_display_list_overrun(root: Path) -> None:
    path = root / "GPU/GPUCommon.cpp"
    old = """            memcpy(&dls[i], &oldDL, sizeof(DisplayList));
            // Fix the other fields.  Let's hope context wasn't important, it was a pointer.
            dls[i].context = 0;
            dls[i].offsetAddr = oldDL.offsetAddr;
            dls[i].bboxResult = oldDL.bboxResult;
            dls[i].stackAddr = 0;"""
    new = """            // The legacy v1 layout is not guaranteed to have the same size
            // as the current DisplayList on every ABI. Rebuild it field by
            // field instead of reading sizeof(DisplayList) bytes from oldDL.
            dls[i] = DisplayList{};
            dls[i].id = oldDL.id;
            dls[i].startpc = oldDL.startpc;
            dls[i].pc = oldDL.pc;
            dls[i].stall = oldDL.stall;
            dls[i].state = oldDL.state;
            dls[i].signal = oldDL.signal;
            dls[i].subIntrBase = oldDL.subIntrBase;
            dls[i].subIntrToken = oldDL.subIntrToken;
            for (unsigned entry = 0; entry < 32; ++entry)
                dls[i].stack[entry] = oldDL.stack[entry];
            dls[i].stackptr = oldDL.stackptr;
            dls[i].interrupted = oldDL.interrupted;
            dls[i].waitTicks = oldDL.waitTicks;
            dls[i].interruptsEnabled = oldDL.interruptsEnabled;
            dls[i].pendingInterrupt = oldDL.pendingInterrupt;
            dls[i].started = oldDL.started;
            // contextPtr was a process pointer in the old save-state layout.
            // It cannot be restored as a valid pointer in this process.
            dls[i].context = 0;
            dls[i].offsetAddr = oldDL.offsetAddr;
            dls[i].bboxResult = oldDL.bboxResult;
            // stackAddr and padding remain zero from value initialization."""
    replace_exact(path, old, new, "ABI-safe legacy DisplayList v1 restore")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: apply_hotpath_patch.py SOURCE_DIR", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    patch_ecdsa_output_overrun(root)
    patch_legacy_display_list_overrun(root)
    patch_texture_scaler(root)
    targets = (root / "Wii/Build.cmake", root / "Wii/tests/HostBuild.cmake")
    build_cmake = targets[0]
    build_text = build_cmake.read_text(encoding="utf-8")
    platform_block = """add_definitions(-DNO_VULKAN -DMOBILE_DEVICE -D__STDC_CONSTANT_MACROS
  -DSHARED_ZLIB -D_GNU_SOURCE -DWORDS_BIGENDIAN)
"""
    platform_replacement = platform_block + """# Load PPSSPP platform and architecture feature macros for every translation unit.
add_compile_options(-include "${CMAKE_SOURCE_DIR}/ppsspp_config.h")
"""
    platform_count = build_text.count(platform_block)
    if platform_count != 1:
        raise SystemExit(f"Expected exactly one platform definition block in {build_cmake}; found {platform_count}")
    build_cmake.write_text(build_text.replace(platform_block, platform_replacement, 1), encoding="utf-8")
    print(f"Updated {build_cmake.relative_to(root)} platform configuration")

    for path in targets:
        text = path.read_text(encoding="utf-8")
        count = text.count(OLD)
        if count != 1:
            raise SystemExit(f"Expected exactly one optimization block in {path}; found {count}")
        path.write_text(text.replace(OLD, NEW, 1), encoding="utf-8")
        print(f"Updated {path.relative_to(root)} optimization flags")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
