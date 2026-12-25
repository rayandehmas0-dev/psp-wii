#!/usr/bin/env python3
"""Static regression checks for zero-length PBP subfile handling."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_pbp_reader_safety.py SOURCE_DIR")
    path = Path(sys.argv[1]).resolve() / "Core/ELF/PBPReader.cpp"
    source = path.read_text(encoding="utf-8")

    vector_guard = (
        "out->resize(expected);\n"
        "\t// PBP metadata sections may legally be empty. Never index an empty vector.\n"
        "\tif (expected == 0)\n"
        "\t\treturn true;\n"
        "\tsize_t bytes = file_->ReadAt(off, expected, &(*out)[0]);"
    )
    string_guard = (
        "out->resize(expected);\n"
        "\t// Avoid issuing a zero-byte read for an empty PBP metadata section.\n"
        "\tif (expected == 0)\n"
        "\t\treturn;\n"
        "\tsize_t bytes = file_->ReadAt(off, expected, (void *)out->data());"
    )
    constructor_guards = (
        "const s64 sourceSize = fileLoader->FileSize();",
        "if (sourceSize < static_cast<s64>(sizeof(header_)))",
        "u64 previousOffset = sizeof(header_);",
        "if (offset < previousOffset || offset > fileSize_)",
    )
    if not all(marker in source for marker in constructor_guards):
        raise SystemExit("FAIL: PBP constructor must validate file size and monotonic in-range offsets")
    print("PASS: PBP constructor rejects truncated files and invalid/decreasing/out-of-range offsets")

    if "if (!file_ || !out)" not in source:
        raise SystemExit("FAIL: null PBP vector output is not guarded")
    if "if (!out) {" not in source:
        raise SystemExit("FAIL: null PBP string output is not guarded")
    print("PASS: PBP subfile output pointers are checked")

    for label, marker in (
        ("vector subfile zero-length guard precedes element access", vector_guard),
        ("string subfile zero-length guard precedes read", string_guard),
    ):
        if marker not in source:
            raise SystemExit(f"FAIL: {label}")
        print(f"PASS: {label}")

    if source.count("&(*out)[0]") != 1:
        raise SystemExit("FAIL: unexpected PBP vector element-pointer access count")
    print("PASS: the only PBP vector element-pointer access is guarded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
