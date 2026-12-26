#pragma once
#include <Arduino.h>
// Portable software SPI: mode 0 / MSB first; actual SCLK <= requested rate.
// Uses PB0=MISO, PB2=SCLK, PB3=MOSI in the bridge's PA=0..31/PB=32..63 numbering.
static const uint8_t MSBFIRST=1, SPI_MODE0=0;
struct SPISettings {
  uint32_t hz;
  SPISettings(uint32_t frequency, uint8_t, uint8_t) : hz(frequency) {}
};
class SPIClass {
public:
  SPIClass(uint32_t miso=32, uint32_t sck=34, uint32_t mosi=35)
      : _miso(miso), _sck(sck), _mosi(mosi), _halfUs(1) {}
  void begin() {
    digitalWrite(_sck, LOW); pinMode(_sck, OUTPUT);
    digitalWrite(_mosi, LOW); pinMode(_mosi, OUTPUT); pinMode(_miso, INPUT);
  }
  void beginTransaction(SPISettings settings) {
    _halfUs = settings.hz >= 500000 ? 1 : (500000UL + settings.hz - 1) / settings.hz;
    digitalWrite(_sck, LOW);
  }
  uint8_t transfer(uint8_t value) {
    uint8_t result=0;
    for (uint8_t bit=0; bit<8; ++bit) {
      digitalWrite(_mosi, (value & 0x80) ? HIGH : LOW); value <<= 1;
      delayMicroseconds(_halfUs); digitalWrite(_sck, HIGH);
      result = uint8_t((result << 1) | (digitalRead(_miso) ? 1 : 0));
      delayMicroseconds(_halfUs); digitalWrite(_sck, LOW);
    }
    return result;
  }
  void endTransaction() {}
private:
  uint32_t _miso, _sck, _mosi, _halfUs;
};
extern SPIClass SPI;
