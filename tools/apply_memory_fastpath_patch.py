#!/usr/bin/env python3
"""Route ordinary mapped PSP loads/stores through the precomputed Wii page map."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_memory_fastpath_patch.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    path = source / "Wii/MemoryInterpreter.h"
    text = path.read_text(encoding="utf-8")

    helper = "__attribute__((always_inline)) inline uint8_t *InterpreterMemoryPointer("
    if helper not in text:
        raise SystemExit("InterpreterMemoryPointer helper is missing; refusing to patch")

    old = "uint8_t *p=addressSpace.Contiguous(merge?address&~3u:address,bytes);"
    new = "uint8_t *p=InterpreterMemoryPointer(merge?address&~3u:address,bytes);"

    if new in text:
        print("Ordinary mapped loads/stores already use InterpreterMemoryPointer")
        return 0
    if text.count(old) != 1:
        raise SystemExit(
            f"Expected exactly one ordinary load/store translation call; found {text.count(old)}"
        )

    start = text.find("inline bool InterpretMemory(")
    end = text.find("// Raw COP1 transfers", start)
    if start < 0 or end < 0:
        raise SystemExit("Could not isolate InterpretMemory for bounded patch validation")
    body = text[start:end]
    if body.count(old) != 1 or "addressSpace.Contiguous(" in body.replace(old, ""):
        raise SystemExit("Unexpected translation logic in InterpretMemory; refusing patch")

    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print("Patched ordinary aligned PSP loads/stores to use the precomputed page map")
    print("Unaligned/invalid/MMIO paths remain on the existing interpreter fallback")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
