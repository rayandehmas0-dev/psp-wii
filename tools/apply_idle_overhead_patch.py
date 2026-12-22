#!/usr/bin/env python3
"""Avoid periodic FPS/heap sampling when the user-disabled overlay is hidden."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_idle_overhead_patch.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    path = source / "Wii/Perf.cpp"
    text = path.read_text(encoding="utf-8")

    include = '#include "Wii/Settings.h"\n'
    include_anchor = '#include "Wii/Perf.h"\n'
    if include not in text:
        if text.count(include_anchor) != 1:
            raise SystemExit("Perf.cpp settings include anchor is not unique")
        text = text.replace(include_anchor, include_anchor + include, 1)

    old = "  UpdateSnapshot();\n  const uint64_t span = PerfTime() - beginning;"
    new = (
        "  // No consumer displays PerfSnapshot while the overlay is disabled.\n"
        "  // Keep the separate two-second memory-pressure check below active.\n"
        "  if (GetSettings().performanceOverlay) UpdateSnapshot();\n"
        "  const uint64_t span = PerfTime() - beginning;"
    )
    if new in text:
        print("PerfSnapshot sampling is already gated by the overlay setting")
    else:
        if text.count(old) != 1:
            raise SystemExit("PerfReport snapshot anchor is not unique")
        text = text.replace(old, new, 1)
        path.write_text(text, encoding="utf-8")
        print("Disabled unused half-second PerfSnapshot sampling when overlay is off")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
