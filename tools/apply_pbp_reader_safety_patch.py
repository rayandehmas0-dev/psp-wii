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
        "\tfileSize_ = (size_t)fileLoader->FileSize();",
        "\tconst s64 sourceSize = fileLoader->FileSize();\n"
        "\tif (sourceSize < static_cast<s64>(sizeof(header_))) {\n"
        "\t\tERROR_LOG(LOADER, \"PBP is too small to be valid: %s\", fileLoader->Path().c_str());\n"
        "\t\treturn;\n"
        "\t}\n"
        "\tfileSize_ = static_cast<size_t>(sourceSize);",
    )
    replace_once(
        path,
        '\tVERBOSE_LOG(LOADER, "Loading PBP, version = %08x", header_.version);\n\tfile_ = fileLoader;',
        '\tVERBOSE_LOG(LOADER, "Loading PBP, version = %08x", header_.version);\n'
        '\t// Validate offsets before GetSubFileSize subtracts adjacent values.\n'
        '\tu64 previousOffset = sizeof(header_);\n'
        '\tfor (unsigned i = 0; i < 8; ++i) {\n'
        '\t\tconst u64 offset = header_.offsets[i];\n'
        '\t\tif (offset < previousOffset || offset > fileSize_) {\n'
        '\t\t\tERROR_LOG(LOADER, "Invalid PBP section offset %u", i);\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t\tpreviousOffset = offset;\n'
        '\t}\n'
        '\tfile_ = fileLoader;',
    )
    replace_once(
        path,
        '\tif (!file_) {\n\t\treturn false;\n\t}\n\n\tconst size_t expected = GetSubFileSize(file);',
        '\tif (!file_ || !out) {\n\t\treturn false;\n\t}\n\n\tconst size_t expected = GetSubFileSize(file);',
    )
    replace_once(
        path,
        '\tif (!file_) {\n\t\tout->clear();\n\t\treturn;\n\t}',
        '\tif (!out) {\n\t\treturn;\n\t}\n\tif (!file_) {\n\t\tout->clear();\n\t\treturn;\n\t}',
    )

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
