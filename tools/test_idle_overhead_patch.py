#!/usr/bin/env python3
"""Verify the idle-overhead trim preserves memory-pressure handling."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_idle_overhead_patch.py UPSTREAM_SOURCE_DIR")

    root = Path(sys.argv[1]).resolve()
    perf = (root / "Wii/Perf.cpp").read_text(encoding="utf-8")
    profile = (Path(__file__).resolve().parent.parent / "profiles/wii.ini").read_text(encoding="utf-8")

    required = (
        "if (GetSettings().performanceOverlay) UpdateSnapshot();",
        'PerfMemory("runtime");ResetWindow();return false;',
        "ReleaseSoftwareVertexCaches()",
        "GXReleaseReadbackScratch()",
    )
    missing = [item for item in required if item not in perf]
    if missing:
        raise SystemExit("FAIL: missing required performance/memory behavior: " + repr(missing))

    for key in ("performance_overlay=0", "logging=0", "cpu_profile=0", "diagnostic_level=0"):
        if key not in profile:
            raise SystemExit(f"FAIL: expected quiet default profile entry {key!r}")

    if perf.count("if (GetSettings().performanceOverlay) UpdateSnapshot();") != 1:
        raise SystemExit("FAIL: PerfSnapshot sampling gate is missing or duplicated")

    print("PASS: hidden overlay sampling is gated; periodic heap-pressure handling and cache release remain enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
