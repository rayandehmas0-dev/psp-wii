#!/usr/bin/env python3
"""Compile and run the host-side Broadway emitter regression fixture."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_ppc_jit_emitter.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    repo_tools = Path(__file__).resolve().parent
    emitter_cpp = source / "Wii/PowerPCJitEmitter.cpp"
    test_cpp = repo_tools / "ppc_jit_stage1/ppc_jit_emitter_test.cpp"
    budget_test_cpp = source / "Wii/tests/JitBlockBudgetTests.cpp"
    if not emitter_cpp.is_file() or not test_cpp.is_file() or not budget_test_cpp.is_file():
        raise SystemExit("Emitter source or host regression test is missing")

    compiler = os.environ.get("CXX", "g++")
    with tempfile.TemporaryDirectory(prefix="ppc-jit-emitter-") as tmp:
        binary = Path(tmp) / "ppc-jit-emitter-test"
        command = [
            compiler, "-std=c++11", "-O2", "-Wall", "-Wextra", "-Werror",
            "-I", str(source),
            str(emitter_cpp), str(test_cpp), "-o", str(binary),
        ]
        print("Compiling Broadway emitter host fixture:", " ".join(command))
        subprocess.run(command, check=True)
        subprocess.run([str(binary)], check=True)

        budget_binary = Path(tmp) / "jit-block-budget-test"
        budget_command = [
            compiler, "-std=c++11", "-O2", "-Wall", "-Wextra", "-Werror",
            "-I", str(source), str(budget_test_cpp), "-o", str(budget_binary),
        ]
        print("Compiling JIT timing/stop-boundary tests:", " ".join(budget_command))
        subprocess.run(budget_command, check=True)
        subprocess.run([str(budget_binary)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
