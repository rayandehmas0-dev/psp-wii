#!/usr/bin/env python3
"""Compile and run the host-only PSP library/browser regression fixture."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_psp_library.py SOURCE_DIR")
    source = Path(sys.argv[1]).resolve()
    repo = Path(__file__).resolve().parent
    required = {
        "Storage.h": (source / "Wii/Storage.h", "psp/games/"),
        "Main.cpp": (source / "Wii/Main.cpp", "g_Config.memStickDirectory = pspRoot;"),
        "Menu.cpp": (source / "Wii/Menu.cpp", "Find searches this device for ISO/CSO/PBP."),
    }
    for name, (path, marker) in required.items():
        if marker not in path.read_text(encoding="utf-8"):
            raise SystemExit(f"FAIL: {name} is missing PSP-library integration marker: {marker}")

    for name, (path, markers) in {
        "Main.cpp storage roots": (
            source / "Wii/Main.cpp",
            (
                'File::CreateFullPath(pspRoot + "PSP/SAVEDATA/");',
                'File::CreateFullPath(pspRoot + "PSP/SYSTEM/");',
                'File::CreateFullPath(pspRoot + "PSP/TEXTURES/");',
                'g_Config.memStickDirectory = pspRoot;',
                'g_Config.Load((systemRoot + "ppsspp.ini").c_str());',
                'Wii::SaveSettings(wiiSettingsPath)',
            ),
        ),
        "System.cpp PSP folders": (
            source / "Core/System.cpp",
            (
                'return g_Config.memStickDirectory + "PSP/SAVEDATA/";',
                'return g_Config.memStickDirectory + "PSP/PPSSPP_STATE/";',
                'return g_Config.memStickDirectory + "PSP/TEXTURES/";',
            ),
        ),
        "sceIo.cpp memory-stick mount": (
            source / "Core/HLE/sceIo.cpp",
            ('DirectoryFileSystem(&pspFileSystem, g_Config.memStickDirectory, FILESYSTEM_SIMULATE_FAT32)',),
        ),
        "TextureReplacer.cpp per-game root": (
            source / "Core/TextureReplacer.cpp",
            ('basePath_ = GetSysDirectory(DIRECTORY_TEXTURES) + gameID_ + "/";',),
        ),
        "Config.cpp texture replacement default": (
            source / "Core/Config.cpp",
            ('ReportedConfigSetting("ReplaceTextures", &g_Config.bReplaceTextures, true, true, true)',),
        ),
    }.items():
        text = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in text:
                raise SystemExit(f"FAIL: {name} is missing path/config marker: {marker}")

    compiler = os.environ.get("CXX", "g++")
    with tempfile.TemporaryDirectory(prefix="ppsspp4wii-pbp-test-") as tmp:
        binary = Path(tmp) / "psp-library-tests"
        command = [
            compiler, "-std=c++11", "-O2", "-Wall", "-Wextra",
            "-I", str(source),
            str(source / "Wii/DiscBrowser.cpp"),
            str(repo / "psp_library_test.cpp"),
            "-o", str(binary),
        ]
        subprocess.run(command, check=True)
        subprocess.run([str(binary)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
