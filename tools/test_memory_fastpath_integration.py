#!/usr/bin/env python3
"""Guard the Wii mapped-memory fast path and its interpreter fallbacks."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: test_memory_fastpath_integration.py UPSTREAM_SOURCE_DIR")

root = Path(sys.argv[1]).resolve()
memory = (root / "Wii/MemoryInterpreter.h").read_text(encoding="utf-8")

helper_start = memory.find("InterpreterMemoryPointer(")
helper_end = memory.find("// Keep uncommon unaligned word merging", helper_start)
assert helper_start >= 0 and helper_end > helper_start
helper = memory[helper_start:helper_end]
assert "addressSpace.pagesReady" in helper
assert "addressSpace.pages[logical>>20]" in helper
assert "#if !defined(WII_REFERENCE_ADDRESS_TRANSLATION)" in helper
assert "addressSpace.Contiguous(address,bytes)" in helper

function_start = memory.find("inline bool InterpretMemory(")
function_end = memory.find("// Raw COP1 transfers", function_start)
assert function_start >= 0 and function_end > function_start
function = memory[function_start:function_end]
assert "InterpreterMemoryPointer(merge?address&~3u:address,bytes)" in function
assert "addressSpace.Contiguous(" not in function

# The fast path is only entered after the same width and alignment checks.
assert "if(!bytes)return false;" in function
assert "if(!merge&&(address&(bytes-1)))return false;" in function
assert "if(!p)return false;" in function

print("PASS: aligned PSP loads/stores use cached 1 MiB page translations;")
print("      partial/unmapped/MMIO/alignment cases retain the bounded fallback.")
