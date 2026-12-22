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
