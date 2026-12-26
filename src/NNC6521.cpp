#include "NNC6521.h"
using namespace NNC6521Reg;

NNC6521::NNC6521(Pin csPin, Pin enablePin, Pin resetPin, SPIClass &spi)
    : _spi(spi), _cs(csPin), _enable(enablePin), _reset(resetPin),
      _error(Error::None), _begun(false), _managed(false),
      _ready{false, false}, _running{false, false}, _synchronized(false),
      _control{6, 6}, _divider(0) {}

bool NNC6521::fail(Error e) { _error = e; return false; }
bool NNC6521::validChannel(Channel ch) { return static_cast<uint8_t>(ch) < 2; }
uint8_t NNC6521::waveAddress(Channel ch, uint8_t offset) {
  return offset + (ch == Channel::CH2 ? 0x40 : 0);
}
bool NNC6521::validRegister(Bank bank, uint8_t a) {
  if (bank == Bank::General)
    return (a >= 1 && a <= 3) || a == 0x23 || (a >= 0x30 && a <= 0x3A) ||
           (a >= 0x40 && a <= 0x48) || a == 0x52 || a == 0x53;
  if (bank != Bank::Waveform || a > 0x71) return false;
  a &= 0x3F;
  // Detailed table 6-40 explicitly defines 0x0D (summary table has a typo).
  return a <= 0x0D || (a >= 0x20 && a <= 0x2E) || a == 0x31;
}

uint8_t NNC6521::read(Bank bank, uint8_t address) {
  _spi.beginTransaction(SPISettings(_options.spiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(_cs, LOW);
  delayMicroseconds(1);
  _spi.transfer(address);
  _spi.transfer(static_cast<uint8_t>(bank));
  if (_options.readDelayUs) delayMicroseconds(_options.readDelayUs);
  uint8_t result = _spi.transfer(0);
  delayMicroseconds(1);
  digitalWrite(_cs, HIGH);
  delayMicroseconds(1);
  _spi.endTransaction();
  return result;
}
void NNC6521::write(Bank bank, uint8_t address, uint8_t value) {
  _spi.beginTransaction(SPISettings(_options.spiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(_cs, LOW);
  delayMicroseconds(1);
  _spi.transfer(address);
  _spi.transfer(0x80 | static_cast<uint8_t>(bank));
  _spi.transfer(value);
  _spi.transfer(0);
  delayMicroseconds(1);
  digitalWrite(_cs, HIGH);
  delayMicroseconds(1);
  _spi.endTransaction();
}
void NNC6521::emergencyStop() {
  ++_generation;
  // Best effort SPI shutdown followed by hardware shutdown if CHIP_EN is wired.
  write(Bank::Waveform, CONTROL, 0);
  write(Bank::Waveform, CONTROL + 0x40, 0);
  write(Bank::General, GLOBAL_ENABLE, 0);
  write(Bank::General, ANALOG_ENABLE1, 0);
  write(Bank::General, ANALOG_ENABLE2, 0);
  if (_enable != NoPin) digitalWrite(_enable, LOW);
  _begun = _managed = _synchronized = false;
  _ready[0] = _ready[1] = _running[0] = _running[1] = false;
  _calibration = CalibrationInfo();
  _waveInterruptEnabled[0] = _waveInterruptEnabled[1] = false;
}
bool NNC6521::checkedWrite(Bank bank, uint8_t address, uint8_t value) {
  write(bank, address, value);
  if (read(bank, address) == value) return true;
  emergencyStop();
  return fail(Error::ReadbackMismatch);
}
bool NNC6521::update(Bank bank, uint8_t address, uint8_t mask, uint8_t value) {
  return checkedWrite(bank, address, (read(bank, address) & ~mask) | (value & mask));
}
bool NNC6521::writeLE(Bank bank, uint8_t address, uint32_t value, uint8_t bytes) {
  for (uint8_t i = 0; i < bytes; ++i) {
    if (!checkedWrite(bank, address + i, static_cast<uint8_t>(value))) return false;
    value >>= 8;
  }
  return true;
}
bool NNC6521::requireManaged(bool idle) {
  if (!_begun || !_managed) return fail(Error::NotInitialized);
  if (idle && (_running[0] || _running[1])) return fail(Error::Busy);
  _error = Error::None;
  return true;
}

bool NNC6521::begin() { return begin(BeginOptions()); }
bool NNC6521::begin(const BeginOptions &o) {
  if (_cs == NoPin || _cs == _enable || _cs == _reset ||
      (_enable != NoPin && _enable == _reset) || o.spiHz == 0 || o.spiHz > 16000000 ||
      o.sourceClockHz == 0 || o.sourceClockHz > 10000000 ||
      o.readDelayUs > 16000 || o.resetPulseMs == 0)
    return fail(Error::InvalidArgument);
  if (_begun) end();
  ++_generation;
  _options = o;
  _error = Error::None;
  digitalWrite(_cs, HIGH); pinMode(_cs, OUTPUT);
  if (_enable != NoPin) { digitalWrite(_enable, LOW); pinMode(_enable, OUTPUT); }
  if (_reset != NoPin) { digitalWrite(_reset, LOW); pinMode(_reset, OUTPUT); }
  if (o.initializeSPI) _spi.begin();
  if (_enable != NoPin) digitalWrite(_enable, HIGH);
  if (_reset != NoPin) { delay(o.resetPulseMs); digitalWrite(_reset, HIGH); }
  delay(o.startupDelayMs);
  _begun = _managed = true;
  _ready[0] = _ready[1] = _running[0] = _running[1] = _synchronized = false;
  _control[0] = _control[1] = 6;
  _waveInterruptEnabled[0] = _waveInterruptEnabled[1] = false;
  _calibration = CalibrationInfo();
  _divider = 0;
  // Clear local enables before removing a possible global enable.
  if (!checkedWrite(Bank::Waveform, CONTROL, 0) ||
      !checkedWrite(Bank::Waveform, CONTROL + 0x40, 0) ||
      !checkedWrite(Bank::General, GLOBAL_ENABLE, 0) ||
      !checkedWrite(Bank::General, ANALOG_ENABLE1, 0) ||
      !checkedWrite(Bank::General, ANALOG_ENABLE2, 0)) return false;
  // No chip ID is documented. Exercise a harmless register with two patterns
  // while outputs are disabled, so stuck-low/high MISO cannot pass begin().
  if (!checkedWrite(Bank::General, PMU, 1) ||
      !checkedWrite(Bank::General, CLOCK, 7) ||
      !checkedWrite(Bank::General, CLOCK, 0) ||
      !checkedWrite(Bank::General, ANALOG_ENABLE0, 2) ||
      !checkedWrite(Bank::General, ANALOG_INTERRUPT_ENABLE, 0) ||
      !checkedWrite(Bank::General, LEAD_CONTROL, 0)) return false;
  write(Bank::General, LEAD_INTERRUPT, 0);
  write(Bank::General, LEAD_INTERRUPT, 2);
  write(Bank::General, LEAD_INTERRUPT, 0);
  write(Bank::General, ANALOG_INTERRUPT_STATUS, 1);
  write(Bank::Waveform, INTERRUPT_CONTROL, 6);
  write(Bank::Waveform, INTERRUPT_CONTROL + 0x40, 6);
  return initializeCalibration();
}
void NNC6521::end() {
  if (_begun) emergencyStop();
}

bool NNC6521::configureWaveform(Channel ch, const uint8_t *samples, size_t count,
                                 const WaveformConfig &c) {
  return configureWaveformImpl(ch, samples, count, c, false);
}

bool NNC6521::validateWaveform(Channel ch, const uint8_t *samples, size_t count,
                                  const WaveformConfig &c, bool otpCurrentChecked) {
  if (!requireManaged(true)) return false;
  const uint8_t gainCode = static_cast<uint8_t>(c.gain);
  if (!validChannel(ch) || !samples || count == 0 || count > 128 ||
      (c.asymmetric && count != 128) || (!c.positiveEnabled && !c.negativeEnabled) ||
      !c.positiveTicks || !c.negativeTicks || c.silentTicks > 0xFFFFFFUL ||
      c.positiveShift > 8 || c.negativeShift > 8 || c.dischargeTicks > 63 ||
      // W26/W66=80h suppressed both output and address events on the bench.
      (c.dischargePositive && !c.dischargeNegative && !c.dischargeTicks) ||
      gainCode > 0x40 || (gainCode & 0x0F) ||
      c.maxCurrentMicroamps == 0 || c.maxCurrentMicroamps > 100000 ||
      (c.alternating && (c.asymmetric || !c.positiveEnabled || c.negativeEnabled ||
                         !c.sourceBEnabled || c.alternatingPeriodTicks == 0)))
    return fail(Error::InvalidArgument);
  uint8_t gain = 16 >> (gainCode >> 4);
  for (size_t i = 0; i < count; ++i) {
    uint16_t pos = (static_cast<uint16_t>(samples[i]) >> c.positiveShift) + c.positiveOffset;
    uint16_t neg = (static_cast<uint16_t>(samples[i]) >> c.negativeShift) + c.negativeOffset;
    bool usesPos = c.positiveEnabled && (!c.asymmetric || i < 64);
    bool usesNeg = c.negativeEnabled && (!c.asymmetric || i >= 64);
    if ((usesPos && (pos > 255 || (!otpCurrentChecked && uint32_t(pos) * gain * 25500UL > c.maxCurrentMicroamps * 1000UL))) ||
        (usesNeg && (neg > 255 || (!otpCurrentChecked && uint32_t(neg) * gain * 25500UL > c.maxCurrentMicroamps * 1000UL))))
      return fail(Error::InvalidArgument);
  }
  return true;
}
bool NNC6521::configureWaveformImpl(Channel ch,const uint8_t *samples,size_t count,
                                   const WaveformConfig &c,bool otpCurrentChecked) {
  if(!validateWaveform(ch,samples,count,c,otpCurrentChecked))return false;
  const uint8_t gainCode=uint8_t(c.gain);
  const uint8_t n = static_cast<uint8_t>(ch), base = waveAddress(ch, 0);
  _ready[n] = false;
  // Tested silicon and the vendor reference select 64+64 with bit 6.
  // A/3 labels bit 7; bench crossover shows it repeats the same half instead.
  _control[n] = 0x06 | (c.asymmetric ? 0x40 : 0);
  uint8_t cfg = 0x40 | (c.positiveEnabled ? 0 : 0x80) | (c.sourceBEnabled ? 8 : 0) |
                (c.negativeEnabled ? 2 : 0) | (c.restTicks ? 1 : 0) |
                (c.silentTicks ? 4 : 0) | (c.alternating ? 0x10 : 0);
  if (!checkedWrite(Bank::Waveform, base + CONTROL, _control[n]) ||
      !checkedWrite(Bank::Waveform, base + CONFIG, cfg) ||
      !checkedWrite(Bank::Waveform, base + POINTS, c.asymmetric ? 64 : uint8_t(count)) ||
      !writeLE(Bank::Waveform, base + REST, c.restTicks, 2) ||
      !writeLE(Bank::Waveform, base + SILENT, c.silentTicks, 3) ||
      !writeLE(Bank::Waveform, base + POSITIVE_INTERVAL, c.positiveTicks, 2) ||
      !writeLE(Bank::Waveform, base + NEGATIVE_INTERVAL, c.negativeTicks, 2) ||
      !writeLE(Bank::Waveform, base + PHASE_DELAY, c.phaseDelayTicks, 2) ||
      // Vendor reply 2026-12-10: use explicit shift mode, including shift 0.
      // 0x80 is unity; 0x00 suppresses output and must never be used here.
      !checkedWrite(Bank::Waveform, base + POSITIVE_SCALE, 0x80 | c.positiveShift) ||
      !checkedWrite(Bank::Waveform, base + NEGATIVE_SCALE, 0x80 | c.negativeShift) ||
      !checkedWrite(Bank::Waveform, base + POSITIVE_OFFSET, c.positiveOffset) ||
      !checkedWrite(Bank::Waveform, base + NEGATIVE_OFFSET, c.negativeOffset) ||
      !checkedWrite(Bank::Waveform, base + CURRENT_GAIN, gainCode) ||
      !checkedWrite(Bank::Waveform, base + DISCHARGE, c.dischargeTicks |
                    (c.dischargePositive ? 0x80 : 0) | (c.dischargeNegative ? 0x40 : 0)) ||
      !writeLE(Bank::Waveform, base + ALTERNATING_PERIOD, c.alternatingPeriodTicks, 2) ||
      !writeLE(Bank::Waveform, base + ALTERNATING_SILENT, c.alternatingSilentTicks, 2)) return false;
  // No auto-increment is documented: one address write + one data write per sample.
  for (size_t i = 0; i < count; ++i) {
    if (!checkedWrite(Bank::Waveform, base + WAVE_ADDRESS, uint8_t(i))) return false;
    write(Bank::Waveform, base + WAVE_DATA, samples[i]);
  }
  // Wave RAM readback semantics are unspecified; do not claim upload verification.
  _ready[n] = true;
  return true;
}

bool NNC6521::start(Channel ch) {
  if (!requireManaged()) return false;
  if (!validChannel(ch)) return fail(Error::InvalidArgument);
  if (_synchronized) return fail(Error::Busy);
  uint8_t n = static_cast<uint8_t>(ch);
  if (!_ready[n]) return fail(Error::NotConfigured);
  if (_running[n]) return true;
  // Enable the driver amplifier together with IDAC, as in the verified reference.
  if (!update(Bank::General, ANALOG_ENABLE1 + n, 9, 9) ||
      !checkedWrite(Bank::Waveform, waveAddress(ch, CONTROL), _control[n] | 1)) return false;
  _running[n] = true;
  return true;
}
bool NNC6521::startSynchronized() {
  if (!requireManaged(true)) return false;
  if (!_ready[0] || !_ready[1]) return fail(Error::NotConfigured);
  if (!update(Bank::General, ANALOG_ENABLE1, 9, 9) ||
      !update(Bank::General, ANALOG_ENABLE2, 9, 9) ||
      !checkedWrite(Bank::Waveform, CONTROL, _control[0]) ||
      !checkedWrite(Bank::Waveform, CONTROL + 0x40, _control[1]) ||
      !checkedWrite(Bank::General, GLOBAL_ENABLE, 1)) return false;
  _synchronized = _running[0] = _running[1] = true;
  return true;
}
bool NNC6521::stop(Channel ch) {
  if (!requireManaged()) return false;
  if (!validChannel(ch)) return fail(Error::InvalidArgument);
  if (_synchronized) return stopAll();
  uint8_t n = static_cast<uint8_t>(ch);
  if (!checkedWrite(Bank::Waveform, waveAddress(ch, CONTROL), _control[n]) ||
      !update(Bank::General, ANALOG_ENABLE1 + n, 9, 0)) return false;
  _running[n] = false;
  return true;
}
bool NNC6521::stopAll() {
  if (!_begun) return fail(Error::NotInitialized);
  _error = Error::None;
  if (!checkedWrite(Bank::Waveform, CONTROL, _control[0]) ||
      !checkedWrite(Bank::Waveform, CONTROL + 0x40, _control[1]) ||
      !checkedWrite(Bank::General, GLOBAL_ENABLE, 0) ||
      !update(Bank::General, ANALOG_ENABLE1, 9, 0) ||
      !update(Bank::General, ANALOG_ENABLE2, 9, 0)) return false;
  _running[0] = _running[1] = _synchronized = false;
  return true;
}
bool NNC6521::isRunning(Channel ch) const {
  return validChannel(ch) && _running[static_cast<uint8_t>(ch)];
}
bool NNC6521::setClock(uint8_t dividerPower, bool clockOutput) {
  if (!requireManaged(true)) return false;
  if (dividerPower > 7) return fail(Error::InvalidArgument);
  if (!checkedWrite(Bank::General, CLOCK, dividerPower | (clockOutput ? 8 : 0))) return false;
  _divider = dividerPower;
  return true;
}
bool NNC6521::microsecondsToTicks(uint32_t us, uint32_t &ticks) const {
  if (!_begun || !_managed) return false;
  const uint64_t denominator = uint64_t(1000000) << _divider;
  const uint64_t result = (uint64_t(us) * _options.sourceClockHz + denominator / 2) / denominator;
  if (result > 0xFFFFFFFFULL) return false;
  ticks = uint32_t(result);
  return true;
}

bool NNC6521::configureLeadOff(const LeadOffConfig &c) {
  if (!requireManaged(true)) return false;
  if (c.channelMask > 3 || c.digitalThreshold > 4095 || !c.countThreshold ||
      c.lowThreshold < -1 || c.lowThreshold > 4095 ||
      c.vdac1 > 1023 || c.vdac2 > 1023 || c.checkMode > 2) return fail(Error::InvalidArgument);
  const uint16_t low = c.checkMode == 1 ? 0 : c.lowThreshold >= 0 ?
      uint16_t(c.lowThreshold) : (c.checkMode == 2 ? c.digitalThreshold : 16);
  if (!checkedWrite(Bank::General, LEAD_CONTROL, (c.channelMask << 4) |
                    (c.checkMode << 2) | (c.delayEnabled ? 0 : 1)) ||
      !writeLE(Bank::General, LEAD_THRESHOLD, c.digitalThreshold, 2) ||
      !writeLE(Bank::General, LEAD_LOW_THRESHOLD, low, 2) ||
      !writeLE(Bank::General, LEAD_DELAY, c.delayTicks, 4) ||
      !checkedWrite(Bank::General, LEAD_COUNT, c.countThreshold)) return false;
  for (uint8_t n = 0; n < 2; ++n) {
    bool enabled = (c.channelMask & (1 << n)) != 0;
    uint16_t vdac = n == 0 ? c.vdac1 : c.vdac2;
    if (!update(Bank::General, ANALOG_ENABLE1 + n, 0x16, enabled ? 0x16 : 0) ||
        !checkedWrite(Bank::General, VDAC1_LOW + 2 * n, uint8_t(vdac)) ||
        !checkedWrite(Bank::General, VDAC1_HIGH + 2 * n, (vdac >> 8) | (enabled ? 0x14 : 0))) return false;
  }
  if (!update(Bank::General, ANALOG_INTERRUPT_ENABLE, 6, 0)) return false;
  uint8_t en = (c.channelMask && c.interruptEnabled) ? 0x10 : 0;
  write(Bank::General, LEAD_INTERRUPT, en);
  write(Bank::General, LEAD_INTERRUPT, en | 2);
  write(Bank::General, LEAD_INTERRUPT, en);
  return true;
}
bool NNC6521::configureLowVoltage(bool enabled, LvdThreshold threshold, bool interruptEnabled) {
  if (!requireManaged(true)) return false;
  if (static_cast<uint8_t>(threshold) > 4) return fail(Error::InvalidArgument);
  return checkedWrite(Bank::General, LVD_THRESHOLD, static_cast<uint8_t>(threshold)) &&
         update(Bank::General, ANALOG_ENABLE0, 1, enabled ? 1 : 0) &&
         update(Bank::General, ANALOG_INTERRUPT_ENABLE, 1, (enabled && interruptEnabled) ? 1 : 0);
}
bool NNC6521::configureWaveformInterrupt(Channel ch, bool enabled, uint8_t firstAddress,
                                        uint8_t secondAddress, uint8_t waveCount) {
  if (!requireManaged(true)) return false;
  if (!validChannel(ch) || firstAddress > 127 || secondAddress > 127)
    return fail(Error::InvalidArgument);
  uint8_t base = waveAddress(ch, 0);
  write(Bank::Waveform, base + INTERRUPT_CONTROL, 6); // Disable and clear before changing addresses.
  _waveInterruptEnabled[uint8_t(ch)] = false;
  if (!checkedWrite(Bank::Waveform, base + INTERRUPT_ADDRESS1, firstAddress) ||
      !checkedWrite(Bank::Waveform, base + INTERRUPT_ADDRESS2, secondAddress) ||
      !checkedWrite(Bank::Waveform, base + INTERRUPT_COUNT, waveCount)) return false;
  write(Bank::Waveform, base + INTERRUPT_CONTROL, enabled ? 1 : 0);
  _waveInterruptEnabled[uint8_t(ch)] = enabled;
  return true;
}
bool NNC6521::readStatus(Status &s) {
  if (!requireManaged()) return false;
  s.analog = read(Bank::General, ANALOG_INTERRUPT_STATUS);
  s.leadOff = read(Bank::General, LEAD_INTERRUPT);
  s.waveform1 = read(Bank::Waveform, INTERRUPT_CONTROL);
  s.waveform2 = read(Bank::Waveform, INTERRUPT_CONTROL + 0x40);
  return true;
}
bool NNC6521::clearLeadOffInterrupt() {
  if (!requireManaged()) return false;
  uint8_t en = read(Bank::General, LEAD_INTERRUPT) & 0x10;
  write(Bank::General, LEAD_INTERRUPT, en);
  write(Bank::General, LEAD_INTERRUPT, en | 2);
  write(Bank::General, LEAD_INTERRUPT, en);
  return true;
}
bool NNC6521::clearLowVoltageInterrupt() {
  if (!requireManaged()) return false;
  write(Bank::General, ANALOG_INTERRUPT_STATUS, 1);
  return true;
}
bool NNC6521::clearWaveformInterrupt(Channel ch, bool first, bool second) {
  if (!requireManaged()) return false;
  if (!validChannel(ch)) return fail(Error::InvalidArgument);
  uint8_t address = waveAddress(ch, INTERRUPT_CONTROL);
  // Preserve the value we wrote: works with vendor bit0 readback and the
  // older tested silicon's bit3 feedback. Never replay status/identity bits.
  uint8_t en = _waveInterruptEnabled[uint8_t(ch)] ? 1 : 0;
  write(Bank::Waveform, address, en | (first ? 2 : 0) | (second ? 4 : 0));
  return true;
}

bool NNC6521::readRegister(Bank bank, uint8_t address, uint8_t &value) {
  if (!_begun) return fail(Error::NotInitialized);
  if (!validRegister(bank, address)) return fail(Error::InvalidArgument);
  _error = Error::None;
  value = read(bank, address);
  return true;
}
bool NNC6521::writeRegisterUnsafe(Bank bank, uint8_t address, uint8_t value) {
  if (!_begun) return fail(Error::NotInitialized);
  if (!validRegister(bank, address)) return fail(Error::InvalidArgument);
  if (_managed && !stopAll()) return false;
  _managed = false;
  _ready[0] = _ready[1] = false;
  _error = Error::None;
  write(bank, address, value);
  return true;
}
bool NNC6521::readCalibrationPoint(Channel ch, uint8_t index, uint16_t &value) {
  if (!requireManaged(true)) return false;
  if (!validChannel(ch) || index >= 25) return fail(Error::InvalidArgument);
  if (_calibration.layout == OtpLayout::Unknown) return fail(Error::CalibrationUnavailable);
  uint8_t address = uint8_t(ch) * 50 + index * 2 +
                    (_calibration.layout == OtpLayout::Current ? 6 : 0);
  value = 0;
  for (uint8_t i = 0; i < 2; ++i) {
    uint8_t byte = readOtpByte(address + i);
    value |= uint16_t(byte) << (8 * i);
  }
  return true;
}
uint8_t NNC6521::readOtpByte(uint8_t address) {
  // Vendor V2.x read sequence; VPP must be 1.8 V. No OTP programming.
  write(Bank::General, 0x1D, address);
  write(Bank::General, 0x1B, 0x54);
  delayMicroseconds(100);
  uint8_t value = read(Bank::General, 0x1E);
  write(Bank::General, 0x1B, 0x50);
  return value;
}
bool NNC6521::readOtpStable(uint8_t address, uint8_t &value) {
  value = readOtpByte(address);
  uint8_t b = readOtpByte(address), c = readOtpByte(address);
  return value == b && b == c;
}
bool NNC6521::probeCalibration(uint8_t base, uint16_t *points) {
  uint16_t lo = 65535, hi = 0;
  bool valid = true;
  for (uint8_t i = 0; i < 25; ++i) {
    uint8_t lsb, msb;
    bool a = readOtpStable(base + 2 * i, lsb);
    bool b = readOtpStable(base + 2 * i + 1, msb);
    uint16_t v = uint16_t(lsb) | (uint16_t(msb) << 8);
    points[i] = v;
    if (!a || !b || v < 2900 || v > 60000) valid = false;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  // Same validity window and clustering criterion as vendor driver 2.5.0.
  return valid && lo && (uint32_t(hi) * 100UL / lo <= 200);
}
bool NNC6521::writeTrim(const uint8_t *values) {
  for (uint8_t i = 0; i < 6; ++i) write(Bank::General, 0x13 + i, values[i]);
  // Copy volatile data registers to analog shadow, then explicitly lock.
  write(Bank::General, 0x1B, 0xAA);
  write(Bank::General, 0x1B, 0);
  for (uint8_t i = 0; i < 6; ++i) {
    if (read(Bank::General, 0x13 + i) != values[i]) {
      emergencyStop();
      return fail(Error::ReadbackMismatch);
    }
    _calibration.trim[i] = values[i];
  }
  // Data readback is not a measurement of the analog trim's electrical effect.
  return true;
}
bool NNC6521::initializeCalibration() {
  uint16_t legacy[2][25];
  bool oldValid[2], newValid[2];
  for (uint8_t ch = 0; ch < 2; ++ch) {
    oldValid[ch] = probeCalibration(ch * 50, legacy[ch]);
    newValid[ch] = probeCalibration(6 + ch * 50, _calibrationPoints[ch]);
  }
  bool oldOk = oldValid[0] && oldValid[1], newOk = newValid[0] && newValid[1];
  _calibration.ambiguousLayout = oldOk && newOk;
  if (oldOk && !newOk) {
    _calibration.layout = OtpLayout::Legacy;
    for (uint8_t ch = 0; ch < 2; ++ch)
      for (uint8_t i = 0; i < 25; ++i) _calibrationPoints[ch][i] = legacy[ch][i];
  } else if (newOk) _calibration.layout = OtpLayout::Current;
  // Unlike the reference fallback, unknown/invalid OTP never claims calibration.
  _calibration.valid[0] = _calibration.valid[1] = oldOk || newOk;

  const uint8_t defaults[6] = {0x10, 0x10, 0x08, 0x40, 0x20, 0x20};
  const uint8_t masks[6] = {0x3F, 0x3F, 0x3F, 0x7F, 0x3F, 0x3F};
  uint8_t copy[6], original[6];
  bool stable = true, nonblank = false, inRange = true, subset = true;
  for (uint8_t i = 0; i < 6; ++i) {
    if (!readOtpStable(0x6A + i, copy[i])) stable = false;
    if (!readOtpStable(0x74 + i, original[i])) stable = false;
    if (copy[i] != 0 && copy[i] != 255) nonblank = true;
    if (copy[i] & uint8_t(~masks[i])) inRange = false;
    if ((original[i] & copy[i]) != original[i]) subset = false;
  }
  if (_calibration.layout == OtpLayout::Current && stable && nonblank && inRange && subset) {
    if (!writeTrim(copy)) return false;
    if (!checkedWrite(Bank::General, 0x12, 0x5A)) return false;
    _calibration.trimSource = TrimSource::OtpCopy;
  } else if (read(Bank::General, 0x12) == 0x5A) {
    for (uint8_t i = 0; i < 6; ++i) _calibration.trim[i] = read(Bank::General, 0x13 + i);
    _calibration.trimSource = TrimSource::Hardware;
  } else {
    if (!writeTrim(defaults)) return false;
    _calibration.trimSource = TrimSource::Defaults;
  }
  // Read the working coefficients again after analog trim has been loaded.
  // The earlier probe only selects the OTP layout/trim-copy policy.
  const uint8_t offset = _calibration.layout == OtpLayout::Legacy ? 0 : 6;
  for (uint8_t ch = 0; ch < 2; ++ch) {
    bool tableStable = true; uint16_t last = 0; bool any = false;
    bool valid = probeCalibration(offset + ch * 50, _calibrationPoints[ch]);
    _calibration.valid[ch] = valid && _calibration.layout != OtpLayout::Unknown;
    if (_calibration.valid[ch]) _calibration.coefficientSource[ch] = CoefficientSource::Factory;
    else {
      // Explicit compatibility data, never relabelled as factory-valid.
      // Unknown layout follows vendor's new-layout fallback, reported as unverified.
      for (uint8_t i=0;i<25;++i) {
        uint8_t lo,hi;
        bool a=readOtpStable(offset+ch*50+2*i,lo), b=readOtpStable(offset+ch*50+2*i+1,hi);
        if (!a || !b) tableStable=false;
        uint16_t v=uint16_t(lo)|(uint16_t(hi)<<8);
        if (!v) { v=last; ++_calibration.repairedPoints[ch]; }
        else { any=true; last=v; if(v<2900 || v>60000) ++_calibration.repairedPoints[ch]; }
        _calibrationPoints[ch][i]=v;
      }
      if (!any || !tableStable) {
        for(uint8_t i=0;i<25;++i) _calibrationPoints[ch][i]=29000;
        _calibration.repairedPoints[ch]=25;
        _calibration.coefficientSource[ch]=CoefficientSource::Defaults;
      } else _calibration.coefficientSource[ch]=CoefficientSource::Repaired;
    }
    buildCurrentSegments(ch);
  }
  // Release OTP read mode even when keeping hardware-loaded trim.
  write(Bank::General, 0x1B, 0);
  return true;
}
bool NNC6521::configureCalibratedWaveform(Channel ch, const uint8_t *shape, size_t count,
                                         uint32_t peakMicroamps, WaveformConfig &config,
                                         uint8_t *output, uint16_t &coefficient) {
  if(!output)return fail(Error::InvalidArgument);
  PreparedWaveform p;
  if(!prepareCurrentWaveform(ch,shape,count,peakMicroamps,config,p) || !applyPreparedWaveform(p))return false;
  for(size_t i=0;i<count;++i)output[i]=p.samples[i];
  config=p.config;coefficient=p.coefficientNa;
  return true;
}

bool NNC6521::makeCalibratedSamples(Channel ch, const uint8_t *shape, size_t count,
                                   uint32_t peakMicroamps, uint8_t *output,
                                   Gain &gain, uint16_t &coefficient) {
  bool clipped=false;
  return convertCurrent(ch,shape,count,peakMicroamps,output,gain,coefficient,CurrentPolicy::FactoryOnly,false,clipped);
}
void NNC6521::buildCurrentSegments(uint8_t ch) {
  for(uint8_t s=0;s<24;++s) {
    uint32_t d=(uint32_t(_calibrationPoints[ch][s])+_calibrationPoints[ch][s+1]+1)/2;
    if(d<2900)d=2900;
    if(d>60000)d=60000;
    _segments[ch][s].coefficient=uint16_t(d);
    _segments[ch][s].low=uint32_t(uint64_t(s)*16384ULL*d/100000ULL)+d/1000;
    _segments[ch][s].high=uint32_t(uint64_t(s+1)*16384ULL*d/100000ULL);
  }
}
bool NNC6521::convertCurrent(Channel ch,const uint8_t *shape,size_t count,uint32_t peakMicroamps,
                             uint8_t *output,Gain &gain,uint16_t &coefficient,
                             CurrentPolicy policy,bool allowClipping,bool &clipped) {
  if (!requireManaged(true)) return false;
  if (!validChannel(ch) || !shape || !output || count == 0 || count > 128 ||
      peakMicroamps < 1000 || peakMicroamps > 100000) return fail(Error::InvalidArgument);
  if (policy!=CurrentPolicy::FactoryOnly && policy!=CurrentPolicy::VendorCompatible) return fail(Error::InvalidArgument);
  if (!_calibration.valid[uint8_t(ch)] && policy==CurrentPolicy::FactoryOnly) return fail(Error::CalibrationUnavailable);
  uint8_t peak = 0;
  for (size_t i = 0; i < count; ++i) if (shape[i] > peak) peak = shape[i];
  if (!peak) return fail(Error::InvalidArgument);
  // Vendor piecewise-constant coefficient, selected by the complete wave's peak.
  uint32_t bestDistance = 0xFFFFFFFFUL;
  uint16_t selected = 0;
  for (uint8_t seg = 0; seg < 24; ++seg) {
    const CurrentSegment &s=_segments[uint8_t(ch)][seg];
    uint16_t d=s.coefficient; uint32_t lo=s.low,hi=s.high;
    uint32_t dist = peakMicroamps < lo ? lo - peakMicroamps : peakMicroamps > hi ? peakMicroamps - hi : 0;
    if (dist < bestDistance) { selected = d; bestDistance = dist; }
    if (!dist) break;
  }
  uint32_t peakCode = uint32_t((uint64_t(peakMicroamps) * 1000 + selected / 2) / selected);
  // Do not silently saturate a requested current that the model cannot represent.
  clipped=peakCode>4095;
  if (clipped && !allowClipping) return fail(Error::InvalidArgument);
  if(peakCode>4095)peakCode=4095;
  uint8_t shift = 0;
  while ((peakCode >> shift) > 255 && shift < 4) ++shift;
  for (size_t i = 0; i < count; ++i) {
    uint64_t numerator = uint64_t(shape[i]) * peakMicroamps * 1000ULL;
    uint32_t denominator = uint32_t(peak) * selected;
    uint32_t code = uint32_t((numerator + denominator / 2) / denominator);
    if(code>4095)code=4095;
    output[i] = uint8_t(code >> shift);
  }
  gain = static_cast<Gain>((4 - shift) << 4);
  coefficient = selected;
  return true;
}
bool NNC6521::prepareCurrentWaveform(Channel ch,const uint8_t *shape,size_t count,
                                     uint32_t peakMicroamps,const WaveformConfig &config,
                                     PreparedWaveform &p,CurrentPolicy policy,bool allowClipping) {
  p.owner=nullptr;
  if(config.positiveShift || config.negativeShift || config.positiveOffset || config.negativeOffset ||
     config.maxCurrentMicroamps>100000 || peakMicroamps>config.maxCurrentMicroamps) return fail(Error::InvalidArgument);
  p.config=config;
  if(!convertCurrent(ch,shape,count,peakMicroamps,p.samples,p.config.gain,p.coefficientNa,policy,allowClipping,p.clipped))return false;
  if(!validateWaveform(ch,p.samples,count,p.config,true))return false;
  p.count=uint8_t(count);p.channel=ch;p.requestedMicroamps=peakMicroamps;p.modeledPeakNanoamps=0;
  const uint8_t gain=16>>(uint8_t(p.config.gain)>>4);
  for(size_t i=0;i<count;++i){uint32_t n=uint32_t(p.samples[i])*gain*p.coefficientNa;if(n>p.modeledPeakNanoamps)p.modeledPeakNanoamps=n;}
  if(p.modeledPeakNanoamps>config.maxCurrentMicroamps*1000UL)return fail(Error::InvalidArgument);
  p.source=_calibration.coefficientSource[uint8_t(ch)];p.owner=this;p.generation=_generation;return true;
}
bool NNC6521::applyPreparedWaveform(const PreparedWaveform &p) {
  if(!requireManaged(true))return false;
  if(p.owner!=this || p.generation!=_generation || !p.count || p.count>128)return fail(Error::InvalidArgument);
  if(p.coefficientNa<2900 || p.coefficientNa>60000 || p.config.positiveShift || p.config.negativeShift ||
     p.config.positiveOffset || p.config.negativeOffset || p.config.maxCurrentMicroamps>100000)return fail(Error::InvalidArgument);
  uint8_t shift=uint8_t(p.config.gain)>>4;
  if(shift>4)return fail(Error::InvalidArgument);
  for(uint8_t i=0;i<p.count;++i)
    if(uint32_t(p.samples[i])*(16>>shift)*p.coefficientNa>p.config.maxCurrentMicroamps*1000UL)return fail(Error::InvalidArgument);
  return configureWaveformImpl(p.channel,p.samples,p.count,p.config,true);
}
const char *NNC6521::errorText(Error e) {
  switch (e) {
    case Error::None: return "OK";
    case Error::NotInitialized: return "Call begin() first";
    case Error::InvalidArgument: return "Invalid argument";
    case Error::Busy: return "Stop output before reconfiguration";
    case Error::NotConfigured: return "Configure waveform before start";
    case Error::ReadbackMismatch: return "SPI register readback mismatch; outputs disabled";
    case Error::CalibrationUnavailable: return "Factory calibration unavailable";
  }
  return "Unknown error";
}
