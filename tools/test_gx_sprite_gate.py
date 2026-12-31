#!/usr/bin/env python3
"""Compile and run the exact GX sprite eligibility policy used by Rasterizer."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_gx_sprite_gate.py UPSTREAM_SOURCE_DIR")
    source = Path(sys.argv[1]).resolve()
    test_cpp = source / "Wii/tests/GXSpriteEligibilityTests.cpp"
    header = source / "Wii/GXSpriteEligibility.h"
    if not test_cpp.is_file() or not header.is_file():
        raise SystemExit("GX sprite eligibility test or header is missing")
    rasterizer = (source / "GPU/Software/Rasterizer.cpp").read_text(encoding="utf-8")
    start = rasterizer.find("bool TryDrawSprite(")
    end = rasterizer.find("\n// Draws triangle", start)
    if start < 0 or end < 0:
        raise SystemExit("Wii TryDrawSprite function is missing")
    sprite = rasterizer[start:end]
    if "int textureBufferWidth=0;u8 *texturePointer=nullptr;" not in sprite:
        raise SystemExit("TryDrawSprite still allocates unused mip-level scratch arrays")
    if "texbufw[" in sprite or "texptr[" in sprite:
        raise SystemExit("TryDrawSprite still indexes the removed scratch arrays")
    if "uint64_t(x1-x0)*(y1-y0)>=32768" not in sprite:
        raise SystemExit("TryDrawSprite does not reject sub-threshold GX sprites before submission")
    memo_test = (source / "Wii/tests/TestSpriteMemo.py").read_text(encoding="utf-8")
    if "int textureBufferWidth=16;" not in memo_test or "uint8_t *texturePointer=" not in memo_test:
        raise SystemExit("Sprite-memo regression fixture is not aligned with scalar scratch state")
    compiler = os.environ.get("CXX", "g++")
    with tempfile.TemporaryDirectory(prefix="gx-sprite-gate-") as tmp:
        binary = Path(tmp) / "gx-sprite-gate-test"
        command = [
            compiler, "-std=c++11", "-O2", "-Wall", "-Wextra", "-Werror",
            "-I", str(source), str(test_cpp), "-o", str(binary),
        ]
        print("Compiling GX sprite eligibility tests:", " ".join(command))
        subprocess.run(command, check=True)
        subprocess.run([str(binary)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
