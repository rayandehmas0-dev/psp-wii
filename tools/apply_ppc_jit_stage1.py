#!/usr/bin/env python3
"""Install Broadway JIT runtime integration and guarded interpreter dispatch."""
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

    # Shared policy and its host test live in the repository tree, while the
    # emitter implementation is copied from the stage-one payload above.
    repo_root = Path(__file__).resolve().parent.parent
    auxiliary = (
        (repo_root / "Wii/JitBlockBudget.h", source / "Wii/JitBlockBudget.h"),
        (repo_root / "Wii/PowerPCJitCache.h", source / "Wii/PowerPCJitCache.h"),
        (repo_root / "Wii/PowerPCJitCache.cpp", source / "Wii/PowerPCJitCache.cpp"),
        (repo_root / "Wii/PowerPCJitCacheWii.h", source / "Wii/PowerPCJitCacheWii.h"),
        (repo_root / "Wii/PowerPCJitCacheWii.cpp", source / "Wii/PowerPCJitCacheWii.cpp"),
        (repo_root / "Wii/PowerPCJitRuntime.h", source / "Wii/PowerPCJitRuntime.h"),
        (repo_root / "Wii/PowerPCJitRuntime.cpp", source / "Wii/PowerPCJitRuntime.cpp"),
        (repo_root / "Wii/tests/JitBlockBudgetTests.cpp",
         source / "Wii/tests/JitBlockBudgetTests.cpp"),
        (repo_root / "Wii/tests/PowerPCJitCacheTests.cpp",
         source / "Wii/tests/PowerPCJitCacheTests.cpp"),
    )
    for origin, destination in auxiliary:
        if not origin.is_file():
            raise SystemExit(f"Missing JIT budget test source: {origin}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = origin.read_bytes()
        if destination.exists():
            if destination.read_bytes() != data:
                raise SystemExit(f"Refusing to overwrite different upstream file: {destination}")
            print(f"Already installed: {destination.relative_to(source)}")
        else:
            shutil.copyfile(origin, destination)
            print(f"Installed: {destination.relative_to(source)}")

    manifest = source / "Wii/Sources.cmake"
    text = manifest.read_text(encoding="utf-8")
    marker = "  Wii/Runtime.cpp\n"
    emitter_entry = "  Wii/PowerPCJitEmitter.cpp\n"
    cache_entry = "  Wii/PowerPCJitCache.cpp\n"
    cache_wii_entry = "  Wii/PowerPCJitCacheWii.cpp\n"
    runtime_entry = "  Wii/PowerPCJitRuntime.cpp\n"
    if emitter_entry not in text:
        if text.count(marker) != 1:
            raise SystemExit("Expected exactly one Wii/Runtime.cpp source-list anchor")
        text = text.replace(marker, marker + emitter_entry, 1)
        print("Registered Wii/PowerPCJitEmitter.cpp in Wii/Sources.cmake")
    if cache_entry not in text:
        if text.count(emitter_entry) != 1:
            raise SystemExit("Expected exactly one emitter source-list entry")
        text = text.replace(emitter_entry, emitter_entry + cache_entry, 1)
        print("Registered Wii/PowerPCJitCache.cpp in Wii/Sources.cmake")
    if cache_wii_entry not in text:
        if text.count(cache_entry) != 1:
            raise SystemExit("Expected exactly one generic JIT cache source entry")
        text = text.replace(cache_entry, cache_entry + cache_wii_entry, 1)
        print("Registered Wii/PowerPCJitCacheWii.cpp in Wii/Sources.cmake")
    if runtime_entry not in text:
        if text.count(cache_wii_entry) != 1:
            raise SystemExit("Expected exactly one Wii cache adapter source entry")
        text = text.replace(cache_wii_entry, cache_wii_entry + runtime_entry, 1)
        print("Registered Wii/PowerPCJitRuntime.cpp in Wii/Sources.cmake")
    manifest.write_text(text, encoding="utf-8")

    # Connect the runtime to the actual MIPS interpreter loop. Eligibility and
    # timing guards live in TryRunBlock; all failed candidates stay interpreted.
    run_loop = source / "Core/MIPS/MIPSTables.cpp"
    run_text = run_loop.read_text(encoding="utf-8")
    include_marker = '#include "Wii/Runtime.h"\n'
    jit_include = '#include "Wii/PowerPCJitRuntime.h"\n'
    if jit_include not in run_text:
        if run_text.count(include_marker) != 1:
            raise SystemExit("Expected exactly one Wii Runtime include anchor in MIPSTables.cpp")
        run_text = run_text.replace(include_marker, include_marker + jit_include, 1)
        print("Added Broadway JIT runtime include")

    dispatch_marker = "bool wasInDelaySlot = curMips->inDelaySlot;\n"
    dispatch_code = """#if !defined(_DEBUG)
                if (Wii::Jit::TryRunBlock(curMips, fetch, globalTicks,
                                          hostCheck, traceInstructions,
                                          wasInDelaySlot,
                                          Wii::EmulationStopRequested())) {
                  if (CoreTiming::GetTicksFromDowncount(curMips->downcount) > globalTicks)
                    return 1;
                  continue;
                }
#endif
"""
    if "Wii::Jit::TryRunBlock(curMips" not in run_text:
        if run_text.count(dispatch_marker) != 1:
            raise SystemExit("Expected exactly one MIPS delay-slot dispatch anchor")
        run_text = run_text.replace(dispatch_marker, dispatch_marker + dispatch_code, 1)
        print("Connected bounded JIT dispatch to MIPSInterpret_RunUntil")
    run_loop.write_text(run_text, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
