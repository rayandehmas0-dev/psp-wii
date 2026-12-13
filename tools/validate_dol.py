#!/usr/bin/env python3
"""Validate Nintendo DOL section ranges and the entry point."""
from pathlib import Path
import struct
import sys


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_dol.py FILE.dol", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    data = path.read_bytes()
    if len(data) < 0x100:
        raise SystemExit("FAIL: file is shorter than the DOL header")

    text_offsets = struct.unpack_from(">7I", data, 0x00)
    data_offsets = struct.unpack_from(">11I", data, 0x1C)
    text_addrs = struct.unpack_from(">7I", data, 0x48)
    data_addrs = struct.unpack_from(">11I", data, 0x64)
    text_sizes = struct.unpack_from(">7I", data, 0x90)
    data_sizes = struct.unpack_from(">11I", data, 0xAC)
    entry = u32(data, 0xE0)

    sections = []
    for kind, offsets, addrs, sizes in (
        ("text", text_offsets, text_addrs, text_sizes),
        ("data", data_offsets, data_addrs, data_sizes),
    ):
        for index, (offset, address, size) in enumerate(zip(offsets, addrs, sizes)):
            if size == 0:
                continue
            if offset < 0x100 or offset + size > len(data):
                raise SystemExit(
                    f"FAIL: {kind}[{index}] has an invalid file range"
                )
            if address == 0 or address + size > 0x1_0000_0000:
                raise SystemExit(f"FAIL: {kind}[{index}] has an invalid load address")
            sections.append((kind, index, address, size))

    if not sections:
        raise SystemExit("FAIL: DOL contains no loadable sections")
    if not any(
        kind == "text" and address <= entry < address + size
        for kind, _, address, size in sections
    ):
        raise SystemExit(f"FAIL: entry point 0x{entry:08x} is outside text sections")

    print(
        f"PASS: structurally valid DOL; {len(sections)} sections; "
        f"entry=0x{entry:08x}; size={len(data)} bytes"
    )
    print("NOTE: this does not prove runtime correctness, game compatibility, or FPS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
