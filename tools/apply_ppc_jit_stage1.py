#!/usr/bin/env python3
"""Install the first, non-executing Broadway code-emitter stage into upstream."""
from pathlib import Path
import shutil
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_ppc_jit_stage1.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    payload = Path(__file__).resolve().parent / "ppc_jit_stage1"
    targets = (
        ("PowerPCJitEmitter.h", source / "Wii/PowerPCJitEmitter.h"),
        ("PowerPCJitEmitter.cpp", source / "Wii/PowerPCJitEmitter.cpp"),
    )

    for name, destination in targets:
        origin = payload / name
        if not origin.is_file():
            raise SystemExit(f"Missing stage-one emitter source: {origin}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = origin.read_bytes()
        if destination.exists():
            if destination.read_bytes() != content:
                raise SystemExit(f"Refusing to overwrite different upstream file: {destination}")
            print(f"Already installed: {destination.relative_to(source)}")
        else:
            shutil.copyfile(origin, destination)
            print(f"Installed: {destination.relative_to(source)}")

    manifest = source / "Wii/Sources.cmake"
    text = manifest.read_text(encoding="utf-8")
    marker = "  Wii/Runtime.cpp\n"
    entry = "  Wii/PowerPCJitEmitter.cpp\n"
    if entry in text:
        print("Wii/Sources.cmake already includes the emitter")
    else:
        if text.count(marker) != 1:
            raise SystemExit("Expected exactly one Wii/Runtime.cpp source-list anchor")
        manifest.write_text(text.replace(marker, marker + entry, 1), encoding="utf-8")
        print("Registered Wii/PowerPCJitEmitter.cpp in Wii/Sources.cmake")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
