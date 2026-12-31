#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the pure GX flat-triangle admission test and verify source integration."""
from pathlib import Path
import subprocess
import sys
import tempfile

if len(sys.argv) != 2:
    raise SystemExit("usage: test_gx_triangle_gate.py UPSTREAM_SOURCE_DIR")
source = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parent.parent
gx = (source / "Wii/GXRender.cpp").read_text(encoding="utf-8")
bridge = (source / "Wii/GXBridge.h").read_text(encoding="utf-8")
rasterizer = (source / "GPU/Software/Rasterizer.cpp").read_text(encoding="utf-8")
assert "bool GXFlatTriangle(" in gx
assert "bool GXFlatTriangle(" in bridge
assert "TryDrawGXFlatTriangle(v0,v1,v2,minX,minY,maxX,maxY)" in rasterizer
assert "Wii::GXFlatTriangleStateEligible(" in rasterizer
test_source = root / "Wii/tests/GXFlatTriangleEligibilityTests.cpp"
with tempfile.TemporaryDirectory(prefix="gx-triangle-gate-") as directory:
    executable = Path(directory) / "test"
    subprocess.run([
        "g++", "-std=c++11", "-O2", "-fsanitize=undefined",
        "-fno-sanitize-recover=all", "-I" + str(root),
        str(test_source), "-o", str(executable)
    ], check=True)
    subprocess.run([str(executable)], check=True)
print("PASS: GX triangle gate and source integration")
