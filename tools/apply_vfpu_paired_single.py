#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install the self-tested Broadway paired-single VFPU arithmetic path."""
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
        shutil.copyfile(origin, destination)
        print("Installed self-tested Broadway paired-single VFPU arithmetic")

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
