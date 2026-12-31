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

    # The reference-translation build option must remain an actual fallback.
    helper_start = text.find(helper)
    helper_end = text.find("// Keep uncommon unaligned word merging", helper_start)
    if helper_start < 0 or helper_end < 0:
        raise SystemExit("Could not isolate the Wii interpreter memory pointer helper")
    helper_body = text[helper_start:helper_end]
    if "#if !defined(WII_REFERENCE_ADDRESS_TRANSLATION)" not in helper_body:
        page_open = "  if(addressSpace.pagesReady) {"
        page_close = "  }\n  return addressSpace.Contiguous(address,bytes);"
        if helper_body.count(page_open) != 1 or helper_body.count(page_close) != 1:
            raise SystemExit("Unexpected page-translation helper layout; refusing patch")
        helper_body = helper_body.replace(
            page_open,
            "#if !defined(WII_REFERENCE_ADDRESS_TRANSLATION)\n" + page_open,
            1,
        )
        helper_body = helper_body.replace(
            page_close,
            "  }\n#endif\n  return addressSpace.Contiguous(address,bytes);",
            1,
        )
        text = text[:helper_start] + helper_body + text[helper_end:]
        print("Kept WII_REFERENCE_ADDRESS_TRANSLATION as a true reference-mode switch")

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
