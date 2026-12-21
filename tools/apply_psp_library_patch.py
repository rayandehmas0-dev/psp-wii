#!/usr/bin/env python3
"""Apply a narrowly-scoped PSP library, PBP preflight, and Wii path patch."""
from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count == 0 and new in source:
        print(f"Already patched: {path.name}")
        return
    if count != 1:
        raise SystemExit(f"Expected one patch anchor in {path}, found {count}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
    print(f"Patched {path}")


def replace_function(path: Path, start: str, end: str, replacement: str) -> None:
    source = path.read_text(encoding="utf-8")
    first = source.find(start)
    if first < 0:
        if replacement in source:
            print(f"Already patched: {path.name}")
            return
        raise SystemExit(f"Missing function anchor in {path}: {start}")
    last = source.find(end, first + len(start))
    if last < 0:
        raise SystemExit(f"Missing end anchor in {path}: {end}")
    source = source[:first] + replacement + source[last:]
    path.write_text(source, encoding="utf-8")
    print(f"Patched function in {path}")


IS_DISC = r'''bool IsDiscFilename(const std::string &name) {
  const size_t dot = name.find_last_of('.');
  if (dot == std::string::npos || name.size() - dot != 4) return false;
  const unsigned char a = FoldASCII(static_cast<unsigned char>(name[dot + 1]));
  const unsigned char b = FoldASCII(static_cast<unsigned char>(name[dot + 2]));
  const unsigned char c = FoldASCII(static_cast<unsigned char>(name[dot + 3]));
  return (a == 'i' && b == 's' && c == 'o') ||
    (a == 'c' && b == 's' && c == 'o') ||
    (a == 'p' && b == 'b' && c == 'p');
}
'''

PROBE_DISC = r'''static uint32_t LE32(const unsigned char *p) {
  return uint32_t(p[0]) | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24;
}

static bool ProbePBP(FILE *file, const unsigned char *header, std::string *error) {
  if (memcmp(header, "\0PBP", 4) != 0) {
    *error = "Not a PBP executable";
    return false;
  }
  if (fseek(file, 0, SEEK_END) != 0) {
    *error = "Cannot determine PBP file size";
    return false;
  }
  const long length = ftell(file);
  if (length < 40) {
    *error = "PBP header is truncated";
    return false;
  }

  // PBPHeader is 40 bytes: magic, version, and eight little-endian offsets.
  // PBPReader subtracts adjacent offsets, so reject decreasing/out-of-range
  // offsets here before the upstream reader can underflow a subfile size.
  uint32_t previous = 40;
  uint32_t offsets[8]{};
  for (unsigned i = 0; i < 8; ++i) {
    offsets[i] = LE32(header + 8 + i * 4);
    if (offsets[i] < 40 || offsets[i] < previous ||
        uint64_t(offsets[i]) > uint64_t(length)) {
      *error = "PBP has an invalid section offset table";
      return false;
    }
    previous = offsets[i];
  }
  if (uint64_t(offsets[6]) >= uint64_t(length)) {
    *error = "PBP contains no PSP/PSAR payload";
    return false;
  }
  return true;
}

bool ProbeDisc(const std::string &path, std::string *error) {
  error->clear();
  FILE *file = fopen(path.c_str(), "rb");
  if (!file) { *error = std::string("Cannot read game: ") + strerror(errno); return false; }
  unsigned char header[40]{};
  if (fread(header, 1, sizeof(header), file) != sizeof(header)) {
    *error = "Game image is empty or truncated"; fclose(file); return false;
  }
  bool valid = false;
  if (!memcmp(header, "\0PBP", 4)) {
    valid = ProbePBP(file, header, error);
  } else if (!memcmp(header, "CISO", 4)) {
    const uint32_t blockSize = LE32(header + 16);
    const uint64_t total = uint64_t(LE32(header + 8)) | uint64_t(LE32(header + 12)) << 32;
    valid = header[20] == 1 && header[21] <= 16 && blockSize >= 2048 && blockSize <= 65536 &&
      (blockSize & (blockSize - 1)) == 0 && total >= 2048 && total <= 0x80000000ULL && total % 2048 == 0;
    if (valid) {
      valid = fseek(file, 0, SEEK_END) == 0;
      const long length = valid ? ftell(file) : -1;
      valid = length >= 0 && static_cast<uint64_t>(length) >=
        24 + ((total + blockSize - 1) / blockSize + 1) * 4;
    }
    if (!valid) *error = "Invalid/unsupported CSO header (requires CSO v1)";
  } else {
    unsigned char pvd[7]{};
    valid = fseek(file, 16 * 2048, SEEK_SET) == 0 && fread(pvd, 1, 7, file) == 7 &&
      pvd[0] == 1 && !memcmp(pvd + 1, "CD001", 5) && pvd[6] == 1;
    if (!valid) *error = "Not a valid ISO9660 PSP image or supported PBP";
  }
  fclose(file);
  return valid;
}
'''


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: apply_psp_library_patch.py SOURCE_DIR", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()

    browser = root / "Wii/DiscBrowser.cpp"
    replace_function(browser, "bool IsDiscFilename(", "std::string ScanReport::Summary()", IS_DISC)
    replace_function(browser, "bool ProbeDisc(", "std::string DisplayFilename(", PROBE_DISC)

    replace_once(
        root / "Wii/Storage.h",
        'inline std::string DiscDirectory(StorageDevice device) { return std::string(DeviceRoot(device))+"disks/"; }',
        'inline std::string DiscDirectory(StorageDevice device) { return std::string(DeviceRoot(device))+"psp/games/"; }',
    )

    menu = root / "Wii/Menu.cpp"
    replace_once(menu, "Find searches this device for ISO/CSO.", "Find searches this device for ISO/CSO/PBP.")
    replace_once(menu, 'if (g.size)', 'if (g.size)')  # Assert the expected menu source is present.
    main_cpp = root / "Wii/Main.cpp"
    replace_once(main_cpp, 'static std::string selectedImage;', 'static std::string selectedImage;\nstatic std::string pspRoot;\nstatic std::string wiiSettingsPath;')
    replace_once(main_cpp, 'g_Config.memStickDirectory = root + "memstick/";',
        'pspRoot = std::string(Wii::DeviceRoot(sourceDevice)) + "psp/";\n'
        '  File::CreateFullPath(pspRoot + "PSP/SAVEDATA/");\n'
        '  File::CreateFullPath(pspRoot + "PSP/SYSTEM/");\n'
        '  File::CreateFullPath(pspRoot + "PSP/TEXTURES/");\n'
        '  g_Config.memStickDirectory = pspRoot;')
    replace_once(main_cpp, 'Wii::MountStorage(sourceDevice);\n     view.rootReadable=', 'Wii::MountStorage(sourceDevice);\n     File::CreateFullPath(directory);\n     view.rootReadable=')
    replace_once(main_cpp, 'else if(games.empty()) view.status="Scan complete: no .iso/.cso names in this folder tree."; ',
        'else if(games.empty()) view.status="Scan complete: no .iso/.cso/.pbp names in this folder tree."; ')
    # The source line has no trailing whitespace in some upstream formatting variants.
    text = main_cpp.read_text(encoding="utf-8")
    old_status = 'else if(games.empty()) view.status="Scan complete: no .iso/.cso names in this folder tree.";'
    new_status = 'else if(games.empty()) view.status="Scan complete: no .iso/.cso/.pbp names in this folder tree.";'
    if old_status in text:
        main_cpp.write_text(text.replace(old_status, new_status, 1), encoding="utf-8")
        print("Updated Main.cpp scan status")
    elif new_status not in text:
        raise SystemExit("Could not locate Main.cpp scan status string")

    replace_once(main_cpp,
        'File::CreateFullPath(root);\n  File::CreateFullPath(root + "memstick/PSP/SYSTEM/");\n  // Read the opt-in before opening or rotating any diagnostic files.\n  Wii::LoadSettings(root + "wii.ini");',
        'File::CreateFullPath(root);\n'
        '  pspRoot = std::string(Wii::DeviceRoot(sourceDevice)) + "psp/";\n'
        '  const std::string systemRoot = pspRoot + "system/";\n'
        '  wiiSettingsPath = systemRoot + "wii.ini";\n'
        '  File::CreateFullPath(pspRoot + "games/");\n'
        '  File::CreateFullPath(pspRoot + "PSP/SAVEDATA/");\n'
        '  File::CreateFullPath(pspRoot + "PSP/SYSTEM/");\n'
        '  File::CreateFullPath(pspRoot + "PSP/TEXTURES/");\n'
        '  File::CreateFullPath(systemRoot);\n'
        '  // Read the opt-in before opening or rotating any diagnostic files.\n'
        '  if (!Wii::LoadSettings(wiiSettingsPath)) Wii::LoadSettings(root + "wii.ini");')
    replace_once(main_cpp, 'g_Config.Load((root + "ppsspp.ini").c_str());',
        'g_Config.Load((systemRoot + "ppsspp.ini").c_str());')
    text = main_cpp.read_text(encoding="utf-8")
    count = text.count('Wii::SaveSettings(root+"wii.ini")')
    if count:
        text = text.replace('Wii::SaveSettings(root+"wii.ini")', 'Wii::SaveSettings(wiiSettingsPath)')
        main_cpp.write_text(text, encoding="utf-8")
        print(f"Moved {count} Wii settings save call(s) to psp/system")
    elif 'Wii::SaveSettings(wiiSettingsPath)' not in text:
        raise SystemExit("Could not locate Wii settings save path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
