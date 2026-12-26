#pragma once
#include <Arduino.h>
#include <SPI.h>
#include "NNC6521Registers.h"

class NNC6521 {
public:
  typedef uint32_t Pin; // Preserve extended Arduino pin numbers (STM32/CH32 etc.).
  static const Pin NoPin = 0xFFFFFFFFUL;
  enum class Channel : uint8_t { CH1 = 0, CH2 = 1 };
  enum class Bank : uint8_t { General = 0, Waveform = 0x40 };
  enum class Gain : uint8_t { X16 = 0x00, X8 = 0x10, X4 = 0x20, X2 = 0x30, X1 = 0x40 };
  // Legacy A/3 voltage names; actual voltage mapping is NOT verified.
  // Tested board at 3.3V: raw codes 0/1 do not flag, 2/3/4 do flag.
  // Vendor reproduced the datasheet mismatch on 2026-12-10; voltages remain unknown.
  // Old voltage names are compatibility aliases only, NOT calibrated thresholds.
  enum class LvdThreshold : uint8_t {
    Code0 = 0, Code1 = 1, Code2 = 2, Code3 = 3, Code4 = 4,
    V4_2 = Code0, V3_9 = Code1, V3_6 = Code2, V3_3 = Code3, V3_0 = Code4
  };
  enum class Error : uint8_t {
    None, NotInitialized, InvalidArgument, Busy, NotConfigured, ReadbackMismatch,
    CalibrationUnavailable
  };
  enum class OtpLayout : uint8_t { Unknown = 0, Legacy = 1, Current = 2 };
  enum class TrimSource : uint8_t { None = 0, Defaults = 1, Hardware = 2, OtpCopy = 3 };
  enum class CurrentPolicy : uint8_t { FactoryOnly = 0, VendorCompatible = 1 };
  enum class CoefficientSource : uint8_t { Unavailable = 0, Factory = 1, Repaired = 2, Defaults = 3 };
  struct CalibrationInfo {
    OtpLayout layout = OtpLayout::Unknown;
    TrimSource trimSource = TrimSource::None;
    bool valid[2] = {false, false};
    bool ambiguousLayout = false;
    uint8_t trim[6] = {};
    CoefficientSource coefficientSource[2] = {CoefficientSource::Unavailable, CoefficientSource::Unavailable};
    uint8_t repairedPoints[2] = {};
  };

  struct BeginOptions {
    uint32_t spiHz = 1000000;
    uint32_t sourceClockHz = 2000000; // Actual HSI/HSE selected by CLKSEL hardware.
    uint16_t readDelayUs = 0;        // Vendor A/6 corrects t6 to 62 ns.
    uint16_t startupDelayMs = 10;    // Conservative host delay, not a specified minimum.
    uint16_t resetPulseMs = 1;
    bool initializeSPI = true;      // false after caller's SPI.begin(custom pins).
  };

  struct WaveformConfig {
    bool asymmetric = false;        // Exactly 128 samples, split into 64 + 64.
    bool positiveEnabled = true;
    bool negativeEnabled = true;
    bool sourceBEnabled = true;
    uint16_t positiveTicks = 2;
    uint16_t negativeTicks = 2;
    uint16_t restTicks = 2;          // 0 disables rest time.
    uint32_t silentTicks = 200;      // 24-bit; 0 disables silent time.
    uint16_t phaseDelayTicks = 0;
    uint8_t positiveShift = 0;      // 0..8, right shift before offset.
    uint8_t negativeShift = 0;
    uint8_t positiveOffset = 0;
    uint8_t negativeOffset = 0;
    Gain gain = Gain::X1;
    uint32_t maxCurrentMicroamps = 100000; // Nominal limit, not measured current.
    bool alternating = false;      // AM: positive envelope only.
    uint16_t alternatingPeriodTicks = 0;
    uint16_t alternatingSilentTicks = 0;
    uint8_t dischargeTicks = 0;     // 0..63. Positive-only discharge requires >=1.
    bool dischargePositive = false;
    bool dischargeNegative = false;
  };

  // Known limitation: false alarms under load and missed open loads were both
  // observed on the resistor bench. See README.md for conditions and counts.
  struct LeadOffConfig {
    uint8_t channelMask = 3;        // bit0 CH1, bit1 CH2; 0 disables both.
    uint16_t digitalThreshold = 240; // Shared high threshold G31/G32.
    uint32_t delayTicks = 240;
    uint8_t countThreshold = 2;
    uint16_t vdac1 = 2;             // 10-bit reference codes, not millivolts.
    uint16_t vdac2 = 2;
    uint8_t checkMode = 0;          // 0 both, 1 high, 2 low.
    bool delayEnabled = true;
    bool interruptEnabled = true;
    // G33/G34. -1 keeps single-threshold calls working: low mode uses
    // digitalThreshold, dual mode uses 16. High-only always clears G33/G34.
    int16_t lowThreshold = -1;      // Explicit experimental range 0..4095.
  };

  // Prepare once outside timing-critical code; reuse while this initialization lives.
  // Application owns storage. Applying a prepared wave never starts output.
  struct PreparedWaveform {
    WaveformConfig config;
    uint8_t samples[128] = {};
    uint8_t count = 0;
    Channel channel = Channel::CH1;
    uint16_t coefficientNa = 0;
    uint32_t requestedMicroamps = 0, modeledPeakNanoamps = 0;
    CoefficientSource source = CoefficientSource::Unavailable;
    bool clipped = false;
    const NNC6521 *owner = nullptr;
    uint32_t generation = 0;
  };

  struct Status {
    uint8_t analog = 0;
    uint8_t leadOff = 0;
    uint8_t waveform1 = 0;
    uint8_t waveform2 = 0;
    bool lowVoltage() const { return (analog & 1) != 0; }
    // Reports the chip's alarm flag only. On the 10 V / 100 ohm bench, CH2
    // falsely flagged 6 of 7 runs at 5 mA in each of two tested settings.
    // A clear flag alone cannot establish contact. This accessor has no side effects.
    bool electrodeOff() const { return (leadOff & 1) != 0; }
    bool firstPoint(Channel ch) const {
      return ((ch == Channel::CH1 ? waveform1 : waveform2) & 0x10) != 0;
    }
    bool secondPoint(Channel ch) const {
      return ((ch == Channel::CH1 ? waveform1 : waveform2) & 0x20) != 0;
    }
  };

  explicit NNC6521(Pin csPin, Pin enablePin = NoPin,
                   Pin resetPin = NoPin, SPIClass &spi = SPI);
  NNC6521(const NNC6521 &) = delete;
  NNC6521 &operator=(const NNC6521 &) = delete;

  bool begin();
  bool begin(const BeginOptions &options);
  void end();                      // Stops outputs; never ends the shared SPI bus.
  Error lastError() const { return _error; }
  static const char *errorText(Error error);

  // Configuration never starts output; rejects changes while either channel runs.
  bool configureWaveform(Channel ch, const uint8_t *samples, size_t count,
                         const WaveformConfig &config);
  bool start(Channel ch);
  bool startSynchronized();        // Uses general 0x03; both channels must be configured.
  bool stop(Channel ch);           // A synchronized run is stopped as a pair.
  bool stopAll();
  bool isRunning(Channel ch) const; // Software state, not a hardware measurement.
  // /2^n, n=0..7. clockOutput controls G02[3], not pin-state feedback.
  // Bench-verified: HSI_OUT_EN high keeps OSC_OUT active even when this bit is false.
  bool setClock(uint8_t dividerPower, bool clockOutput = false);
  bool microsecondsToTicks(uint32_t us, uint32_t &ticks) const;

  bool configureLeadOff(const LeadOffConfig &config);
  bool configureLowVoltage(bool enabled, LvdThreshold threshold = LvdThreshold::Code4,
                           bool interruptEnabled = true);
  bool configureWaveformInterrupt(Channel ch, bool enabled, uint8_t firstAddress,
                                  uint8_t secondAddress, uint8_t waveCount);
  bool readStatus(Status &status); // Poll in loop(); no SPI calls from an ISR.
  bool clearLeadOffInterrupt();
  bool clearLowVoltageInterrupt();
  bool clearWaveformInterrupt(Channel ch, bool first = true, bool second = true);

  bool readRegister(Bank bank, uint8_t address, uint8_t &value);
  // Vendor-reference read sequence, 25 little-endian factory points/channel.
  // Layout-aware, read only; never programs OTP. Raw configureWaveform stays raw.
  bool readCalibrationPoint(Channel ch, uint8_t index, uint16_t &value);
  const CalibrationInfo &calibrationInfo() const { return _calibration; }
  // Normalize the complete unsigned shape to peakMicroamps (1000..100000).
  // Uses validated factory data only. Does not write registers or start output.
  // Raw configureWaveform remains raw; no hidden correction of diagnostic codes.
  bool makeCalibratedSamples(Channel ch, const uint8_t *shape, size_t count,
                             uint32_t peakMicroamps, uint8_t *output,
                             Gain &gain, uint16_t &coefficient);
  // Calibrate AND configure using the OTP current model for the current ceiling.
  // No shifts/offsets; config.gain and output are returned for host reporting.
  // Never starts output. Raw configureWaveform keeps its nominal code ceiling.
  bool configureCalibratedWaveform(Channel ch, const uint8_t *shape, size_t count,
                                   uint32_t peakMicroamps, WaveformConfig &config,
                                   uint8_t *output, uint16_t &coefficient);
  bool prepareCurrentWaveform(Channel ch, const uint8_t *shape, size_t count,
                              uint32_t peakMicroamps, const WaveformConfig &config,
                              PreparedWaveform &prepared,
                              CurrentPolicy policy = CurrentPolicy::FactoryOnly,
                              bool allowClipping = false);
  bool applyPreparedWaveform(const PreparedWaveform &prepared);
  // Expert escape hatch. First call stops managed output; subsequent writes are raw.
  // Invalidates all managed state. Call begin() before using high-level APIs again.
  bool writeRegisterUnsafe(Bank bank, uint8_t address, uint8_t value);

private:
  bool validateWaveform(Channel ch, const uint8_t *samples, size_t count,
                         const WaveformConfig &config, bool otpCurrentChecked);
  bool configureWaveformImpl(Channel ch, const uint8_t *samples, size_t count,
                             const WaveformConfig &config, bool otpCurrentChecked);
  SPIClass &_spi;
  Pin _cs, _enable, _reset;
  BeginOptions _options;
  Error _error;
  bool _begun, _managed, _ready[2], _running[2], _synchronized;
  uint8_t _control[2], _divider;
  bool _waveInterruptEnabled[2] = {false, false};
  CalibrationInfo _calibration;
  uint16_t _calibrationPoints[2][25] = {};
  struct CurrentSegment { uint16_t coefficient; uint32_t low, high; };
  CurrentSegment _segments[2][24] = {};
  uint32_t _generation = 0;

  bool fail(Error error);
  bool requireManaged(bool idle = false);
  static bool validChannel(Channel ch);
  static bool validRegister(Bank bank, uint8_t address);
  static uint8_t waveAddress(Channel ch, uint8_t offset);
  uint8_t read(Bank bank, uint8_t address);
  void write(Bank bank, uint8_t address, uint8_t value);
  bool checkedWrite(Bank bank, uint8_t address, uint8_t value);
  bool update(Bank bank, uint8_t address, uint8_t mask, uint8_t value);
  bool writeLE(Bank bank, uint8_t address, uint32_t value, uint8_t bytes);
  void emergencyStop();
  uint8_t readOtpByte(uint8_t address);
  bool readOtpStable(uint8_t address, uint8_t &value);
  bool probeCalibration(uint8_t base, uint16_t *points);
  bool initializeCalibration();
  bool writeTrim(const uint8_t *values);
  void buildCurrentSegments(uint8_t ch);
  bool convertCurrent(Channel ch, const uint8_t *shape, size_t count, uint32_t peakMicroamps,
                      uint8_t *output, Gain &gain, uint16_t &coefficient,
                      CurrentPolicy policy, bool allowClipping, bool &clipped);
};
