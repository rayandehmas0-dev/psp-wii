// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/DiscBrowser.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include <sys/stat.h>
#include <unistd.h>

static void put32(unsigned char *p, unsigned value) {
  p[0] = value & 255; p[1] = (value >> 8) & 255;
  p[2] = (value >> 16) & 255; p[3] = (value >> 24) & 255;
}
static void writeBytes(const std::string &path, const std::vector<unsigned char> &bytes) {
  FILE *f = fopen(path.c_str(), "wb"); assert(f);
  assert(fwrite(bytes.data(), 1, bytes.size(), f) == bytes.size());
  assert(fclose(f) == 0);
}
static std::vector<unsigned char> makePBP(bool valid) {
  std::vector<unsigned char> bytes(64, 0);
  memcpy(bytes.data(), "\0PBP", 4);
  put32(bytes.data() + 4, 0x00010000);
  const unsigned offsets[8] = {40, 44, 44, 44, 44, 44, 48, valid ? 56u : 65u};
  for (unsigned i = 0; i < 8; ++i) put32(bytes.data() + 8 + i * 4, offsets[i]);
  return bytes;
}
static std::vector<unsigned char> makeISO() {
  std::vector<unsigned char> bytes(17 * 2048 + 7, 0);
  unsigned char *pvd = bytes.data() + 16 * 2048;
  pvd[0] = 1; memcpy(pvd + 1, "CD001", 5); pvd[6] = 1;
  return bytes;
}
static std::vector<unsigned char> makeCSO() {
  std::vector<unsigned char> bytes(40, 0);
  memcpy(bytes.data(), "CISO", 4);
  put32(bytes.data() + 4, 24);
  put32(bytes.data() + 8, 2048);
  put32(bytes.data() + 16, 2048);
  bytes[20] = 1;
  put32(bytes.data() + 24, 32);
  put32(bytes.data() + 28, 32);
  return bytes;
}
int main() {
  char pattern[] = "/tmp/ppsspp4wii-pbp-XXXXXX";
  char *dir = mkdtemp(pattern); assert(dir);
  const std::string root = dir;
  const std::string pbp = root + "/EBOOT.PBP";
  const std::string bad = root + "/bad.pbp";
  const std::string iso = root + "/game.iso";
  const std::string cso = root + "/game.CsO";
  writeBytes(pbp, makePBP(true));
  writeBytes(bad, makePBP(false));
  writeBytes(iso, makeISO());
  writeBytes(cso, makeCSO());

  assert(Wii::IsDiscFilename("EBOOT.PBP"));
  assert(Wii::IsDiscFilename("game.CsO"));
  assert(Wii::IsDiscFilename("game.ISO"));
  assert(!Wii::IsDiscFilename("game.pbp.bak"));
  assert(!Wii::IsDiscFilename(".pbp"));
  assert(!Wii::IsDiscFilename(".iso"));

  std::string error;
  Wii::ScanReport report;
  const auto games = Wii::ScanDiscs(root, &error, &report, false);
  assert(error.empty() && report.folderReadable);
  assert(games.size() == 4 && report.candidates == 4);
  assert(Wii::ProbeDisc(pbp, &error));
  assert(Wii::ProbeDisc(iso, &error));
  assert(Wii::ProbeDisc(cso, &error));
  assert(!Wii::ProbeDisc(bad, &error) && !error.empty());

  for (const auto &game : games) assert(Wii::IsDiscFilename(game.name));
  unlink(pbp.c_str()); unlink(bad.c_str()); unlink(iso.c_str()); unlink(cso.c_str());
  assert(rmdir(root.c_str()) == 0);
  puts("PASS: PSP library browser filters ISO/CSO/PBP; PBP offsets checked before upstream loader; valid synthetic ISO/CSO/PBP fixtures pass.");
  return 0;
}
