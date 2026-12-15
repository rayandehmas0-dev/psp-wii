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

def main() -> int:
    if len(sys.argv) != 2:
        print("usage: apply_hotpath_patch.py SOURCE_DIR", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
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
