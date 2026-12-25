#!/usr/bin/env python3
"""Patch zero-length PBP subfile reads before taking a vector element pointer."""
from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count == 0 and new in source:
        print(f"Already patched: {path}")
        return
    if count != 1:
        raise SystemExit(f"Expected exactly one PBPReader patch anchor in {path}; found {count}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
    print(f"Patched {path}")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: apply_pbp_reader_safety_patch.py SOURCE_DIR", file=sys.stderr)
        return 2
    path = Path(sys.argv[1]).resolve() / "Core/ELF/PBPReader.cpp"

    replace_once(
        path,
        "\tout->resize(expected);\n\tsize_t bytes = file_->ReadAt(off, expected, &(*out)[0]);",
        "\tout->resize(expected);\n"
        "\t// PBP metadata sections may legally be empty. Never index an empty vector.\n"
        "\tif (expected == 0)\n"
        "\t\treturn true;\n"
        "\tsize_t bytes = file_->ReadAt(off, expected, &(*out)[0]);",
    )
    replace_once(
        path,
        "\tout->resize(expected);\n\tsize_t bytes = file_->ReadAt(off, expected, (void *)out->data());",
        "\tout->resize(expected);\n"
        "\t// Avoid issuing a zero-byte read for an empty PBP metadata section.\n"
        "\tif (expected == 0)\n"
        "\t\treturn;\n"
        "\tsize_t bytes = file_->ReadAt(off, expected, (void *)out->data());",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
