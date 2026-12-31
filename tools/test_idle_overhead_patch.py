#!/usr/bin/env python3
"""Verify idle performance timing is removed without disabling memory-pressure handling."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_idle_overhead_patch.py UPSTREAM_SOURCE_DIR")

    root = Path(sys.argv[1]).resolve()
    perf = (root / "Wii/Perf.cpp").read_text(encoding="utf-8")
    header = (root / "Wii/Perf.h").read_text(encoding="utf-8")
    main_cpp = (root / "Wii/Main.cpp").read_text(encoding="utf-8")
    softgpu = (root / "GPU/Software/SoftGpu.cpp").read_text(encoding="utf-8")
    profile = (Path(__file__).resolve().parent.parent / "profiles/wii.ini").read_text(encoding="utf-8")

    required = (
        "if (GetSettings().performanceOverlay) UpdateSnapshot();",
        "static unsigned idlePoll = 0;",
        "if (!PerfCountersEnabled() && (++idlePoll & 255u) != 0) return false;",
        "bool PerfCountersEnabled() { return GetSettings().performanceOverlay || g_Config.bEnableLogging; }",
        "if (!PerfCountersEnabled()) return;",
        'PerfMemory("runtime");ResetWindow();return false;',
        "ReleaseSoftwareVertexCaches()",
        "GXReleaseReadbackScratch()",
    )
    missing = [item for item in required if item not in perf]
    if missing:
        raise SystemExit("FAIL: missing required performance/memory behavior: " + repr(missing))

    if "bool PerfCountersEnabled();" not in header:
        raise SystemExit("FAIL: performance-counter query is not declared")
    for item in (
        "Wii::PerfCountersEnabled()?Wii::PerfTime():0;",
        "Wii::PerfPresent(presentStarted,displayed);",
    ):
        if item not in main_cpp:
            raise SystemExit("FAIL: host-loop timer is not gated: " + item)
    if "Wii::PerfCountersEnabled()?Wii::PerfTime():0;" not in softgpu:
        raise SystemExit("FAIL: per-primitive GE timer is not gated")

    for key in ("performance_overlay=0", "logging=0", "cpu_profile=0", "diagnostic_level=0"):
        if key not in profile:
            raise SystemExit(f"FAIL: expected quiet default profile entry {key!r}")

    if perf.count("if (GetSettings().performanceOverlay) UpdateSnapshot();") != 1:
        raise SystemExit("FAIL: PerfSnapshot sampling gate is missing or duplicated")
    if perf.count("if (!PerfCountersEnabled()) return;") != 3:
        raise SystemExit("FAIL: expected exactly three gated CPU/GE/presentation counters")

    print("PASS: idle CPU/GE/presentation timing is skipped; idle clock polling is reduced; memory-pressure handling remains enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
