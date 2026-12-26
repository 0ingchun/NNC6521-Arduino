#pragma once
#include <stdint.h>
#include <vector>
#include <cassert>
static const uint8_t MSBFIRST = 1, SPI_MODE0 = 0;
struct SPISettings {
  uint32_t hz; uint8_t order, mode;
  SPISettings(uint32_t h, uint8_t o, uint8_t m) : hz(h), order(o), mode(m) {}
};
class SPIClass {
public:
  uint8_t general[256] = {}, wave[256] = {}, ram[2][128] = {};
  uint8_t otp[128] = {}, analogTrim[6] = {};
  int unstableOtpAddress = -1;
  unsigned otpReads = 0;
  std::vector<std::vector<uint8_t> > frames;
  std::vector<uint8_t> current;
  int stuck = -1, corruptAddress = -1, corruptBank = -1;
  bool active = false;
  unsigned beginCount = 0;
  int sclkPin=-1,misoPin=-1,mosiPin=-1,csPin=-1;
  unsigned endCount=0;
  void begin() { ++beginCount; }
  void begin(int sclk,int miso,int mosi,int cs) { begin();sclkPin=sclk;misoPin=miso;mosiPin=mosi;csPin=cs; }
  void end() { ++endCount; }
  void beginTransaction(const SPISettings &s) {
    assert(!active && s.mode == SPI_MODE0 && s.order == MSBFIRST && s.hz > 0);
    active = true; current.clear();
  }
  uint8_t transfer(uint8_t value) {
    assert(active);
    current.push_back(value);
    if (stuck >= 0) return uint8_t(stuck);
    if (current.size() == 2) return current[0];
    if (current.size() == 3 && !(current[1] & 0x80)) {
      uint8_t *regs = (current[1] & 0x40) ? wave : general;
      uint8_t result = regs[current[0]];
      if (!(current[1] & 0x40) && current[0] == 0x1E) {
        const uint8_t addr = general[0x1D] & 0x7F;
        result = otp[addr];
        if (addr == unstableOtpAddress) result ^= (++otpReads & 1);
      }
      if (current[0] == corruptAddress && (current[1] & 0x40) == corruptBank) result ^= 1;
      return result;
    }
    return 0;
  }
  void endTransaction() {
    assert(active && (current.size() == 3 || current.size() == 4));
    frames.push_back(current); active = false;
    if (stuck >= 0 || !(current[1] & 0x80)) return;
    assert(current.size() == 4 && current[3] == 0);
    const uint8_t a = current[0], v = current[2];
    bool w = (current[1] & 0x40) != 0;
    uint8_t *regs = w ? wave : general;
    if (!w && a == 0x53) { regs[a] &= ~(v & 1); return; }
    if (!w && a == 0x3A) {
      uint8_t flag = regs[a] & 1;
      if (!(regs[a] & 2) && (v & 2)) flag = 0;
      regs[a] = (v & 0x12) | flag; return;
    }
    if (w && (a == 0x28 || a == 0x68)) {
      uint8_t flags = regs[a] & 0x30;
      if (v & 2) flags &= ~0x10;
      if (v & 4) flags &= ~0x20;
      regs[a] = flags | ((v & 1) << 3) | (a == 0x68 ? 1 : 0); return;
    }
    regs[a] = v;
    if (!w && a == 0x1B && v == 0xAA)
      for (unsigned i=0;i<6;++i) analogTrim[i] = general[0x13+i];
    if (w && (a == 4 || a == 0x44)) ram[a >> 6][wave[a - 1] & 0x7F] = v;
  }
};
extern SPIClass SPI;
