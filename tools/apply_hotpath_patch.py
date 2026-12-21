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
    source = path.read_text(encoding="utf-8")
    needle = "memcpy(&dls[i], &oldDL, sizeof(DisplayList));"
    if "dls[i] = DisplayList{};" in source and needle not in source:
        print("ABI-safe legacy DisplayList v1 restore already patched")
        return
    if source.count(needle) != 1:
        raise SystemExit(
            f"Expected exactly one current-size legacy DisplayList copy in {path}; "
            f"found {source.count(needle)}"
        )

    copy_at = source.index(needle)
    comment = "// On 32-bit, they're the same, on 64-bit oldDL is bigger."
    comment_at = source.rfind(comment, 0, copy_at)
    line_start = source.rfind("\n", 0, comment_at) + 1 if comment_at >= 0 else source.rfind("\n", 0, copy_at) + 1
    end_marker = "dls[i].stackAddr = 0;"
    marker_at = source.index(end_marker, copy_at)
    line_end = source.find("\n", marker_at)
    if line_end < 0:
        line_end = len(source)
    else:
        line_end += 1

    indent = source[line_start:copy_at] if comment_at < 0 else source[line_start:comment_at]
    body = [
        "// Rebuild the legacy v1 state field-by-field. Never read the current",
        "// structure size from an older, potentially smaller serialized layout.",
        "dls[i] = DisplayList{};",
        "dls[i].id = oldDL.id;",
        "dls[i].startpc = oldDL.startpc;",
        "dls[i].pc = oldDL.pc;",
        "dls[i].stall = oldDL.stall;",
        "dls[i].state = oldDL.state;",
        "dls[i].signal = oldDL.signal;",
        "dls[i].subIntrBase = oldDL.subIntrBase;",
        "dls[i].subIntrToken = oldDL.subIntrToken;",
        "for (unsigned entry = 0; entry < 32; ++entry) {",
        "\tdls[i].stack[entry] = oldDL.stack[entry];",
        "}",
        "dls[i].stackptr = oldDL.stackptr;",
        "dls[i].interrupted = oldDL.interrupted;",
        "dls[i].waitTicks = oldDL.waitTicks;",
        "dls[i].interruptsEnabled = oldDL.interruptsEnabled;",
        "dls[i].pendingInterrupt = oldDL.pendingInterrupt;",
        "dls[i].started = oldDL.started;",
        "// contextPtr was a process pointer in the old save-state layout.",
        "// It cannot be restored as a valid pointer in this process.",
        "dls[i].context = 0;",
        "dls[i].offsetAddr = oldDL.offsetAddr;",
        "dls[i].bboxResult = oldDL.bboxResult;",
        "// stackAddr and padding stay zero from value initialization.",
    ]
    updated = indent + ("\n" + indent).join(body) + "\n"
    path.write_text(source[:line_start] + updated + source[line_end:], encoding="utf-8")
    print("Applied ABI-safe legacy DisplayList v1 restore")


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
