#!/usr/bin/env python3
"""Remove idle performance-counter timing from normal Wii gameplay."""
from pathlib import Path
import sys


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        return text
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"Expected exactly one {label} anchor; found {count}")
    return text.replace(old, new, 1)


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_idle_overhead_patch.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    perf_path = source / "Wii/Perf.cpp"
    perf = perf_path.read_text(encoding="utf-8")

    include = '#include "Wii/Settings.h"\n'
    include_anchor = '#include "Wii/Perf.h"\n'
    if include not in perf:
        if perf.count(include_anchor) != 1:
            raise SystemExit("Perf.cpp settings include anchor is not unique")
        perf = perf.replace(include_anchor, include_anchor + include, 1)

    perf = replace_once(
        perf,
        "uint64_t PerfTime() { return ticks_to_microsecs(gettime()); }\n\nvoid PerfReset()",
        "uint64_t PerfTime() { return ticks_to_microsecs(gettime()); }\n\n"
        "bool PerfCountersEnabled() { return GetSettings().performanceOverlay || g_Config.bEnableLogging; }\n\n"
        "void PerfReset()",
        "performance-counter enable query",
    )

    perf = replace_once(
        perf,
        "void PerfGE(uint64_t start) { const auto elapsed=PerfTime()-start;geTime+=elapsed;totalGE+=elapsed;++draws; }",
        "void PerfGE(uint64_t start) { if (!PerfCountersEnabled()) return; const auto elapsed=PerfTime()-start;geTime+=elapsed;totalGE+=elapsed;++draws; }",
        "GE timing gate",
    )
    perf = replace_once(
        perf,
        "void PerfRun(uint64_t start) { const auto elapsed=PerfTime()-start;runTime+=elapsed;totalRun+=elapsed; }",
        "void PerfRun(uint64_t start) { if (!PerfCountersEnabled()) return; const auto elapsed=PerfTime()-start;runTime+=elapsed;totalRun+=elapsed; }",
        "CPU timing gate",
    )
    perf = replace_once(
        perf,
        "void PerfPresent(uint64_t start,bool displayed) { presentTime+=PerfTime()-start;if(displayed) {++frames;++totalFrames;} }",
        "void PerfPresent(uint64_t start,bool displayed) { if (!PerfCountersEnabled()) return; presentTime+=PerfTime()-start;if(displayed) {++frames;++totalFrames;} }",
        "presentation timing gate",
    )

    perf = replace_once(
        perf,
        "bool PerfReport() {\n  UpdateSnapshot();\n  const uint64_t span = PerfTime() - beginning;",
        "bool PerfReport() {\n"
        "  // The host loop calls this about every millisecond. When no consumer\n"
        "  // is enabled, check the two-second memory-pressure timer only once\n"
        "  // per 256 calls instead of reading the hardware clock every call.\n"
        "  static unsigned idlePoll = 0;\n"
        "  if (!PerfCountersEnabled() && (++idlePoll & 255u) != 0) return false;\n"
        "  if (GetSettings().performanceOverlay) UpdateSnapshot();\n"
        "  const uint64_t span = PerfTime() - beginning;",
        "idle report polling gate",
    )
    perf_path.write_text(perf, encoding="utf-8")

    header_path = source / "Wii/Perf.h"
    header = header_path.read_text(encoding="utf-8")
    header = replace_once(
        header,
        "uint64_t PerfTime();\n",
        "uint64_t PerfTime();\nbool PerfCountersEnabled();\n",
        "performance-counter declaration",
    )
    header_path.write_text(header, encoding="utf-8")

    main_path = source / "Wii/Main.cpp"
    main = main_path.read_text(encoding="utf-8")
    main = replace_once(
        main,
        "const auto runStarted=Wii::PerfTime();",
        "const auto runStarted=Wii::PerfCountersEnabled()?Wii::PerfTime():0;",
        "host-frame CPU timer",
    )
    main = replace_once(
        main,
        "const auto presentStarted=Wii::PerfTime();const bool displayed=WiiVideoPresent();Wii::PerfPresent(presentStarted,displayed);",
        "const auto presentStarted=Wii::PerfCountersEnabled()?Wii::PerfTime():0;const bool displayed=WiiVideoPresent();Wii::PerfPresent(presentStarted,displayed);",
        "presentation timer",
    )
    main_path.write_text(main, encoding="utf-8")

    softgpu_path = source / "GPU/Software/SoftGpu.cpp"
    softgpu = softgpu_path.read_text(encoding="utf-8")
    softgpu = replace_once(
        softgpu,
        "const auto drawStarted=Wii::PerfTime();",
        "const auto drawStarted=Wii::PerfCountersEnabled()?Wii::PerfTime():0;",
        "GE submission timer",
    )
    softgpu_path.write_text(softgpu, encoding="utf-8")

    print("Gated CPU/GE/presentation timers when overlay and file logging are disabled")
    print("Reduced idle PerfReport hardware-clock polling by 256x; retained two-second memory-pressure checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
