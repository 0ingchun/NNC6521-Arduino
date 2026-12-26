#include <NNC6521.h>
#include "BoardConfig.h"
#include <stdlib.h>
#include <string.h>
#include <errno.h>

// ASCII requests: <id> <COMMAND> [unsigned decimal args...]\n
// Responses/events are JSON lines. Protocol specification: docs/TEST_CONSOLE.md.
NNC6521 chip(CS_PIN, ENABLE_PIN, RESET_PIN, CONTROL_SPI);
NNC6521::WaveformConfig staged[2];
uint8_t samples[2][128] = {};
uint8_t present[2][16] = {};
bool applied[2] = {false, false};
bool initialized = false, rawMode = false, active = false;
bool outputArmed=false, rawOutputAllowed=false;
bool heartbeatLost=false;
bool continuousDc=false;
uint32_t heartbeatAt = 0, startedAt = 0, durationMs = 0, polledAt = 0;
const uint32_t HEARTBEAT_TIMEOUT = 1500;
char lineBuffer[256];
size_t lineLength = 0;
bool discardLine = false;

void reply(uint32_t id, bool ok, const char *error = nullptr) {
  CONTROL_SERIAL.print(F("{\"id\":")); CONTROL_SERIAL.print(id);
  CONTROL_SERIAL.print(ok ? F(",\"ok\":true") : F(",\"ok\":false"));
  if (error) { CONTROL_SERIAL.print(F(",\"error\":\"")); CONTROL_SERIAL.print(error); CONTROL_SERIAL.print('"'); }
  CONTROL_SERIAL.println('}');
}
void libraryReply(uint32_t id, bool ok) {
  reply(id, ok, ok ? nullptr : NNC6521::errorText(chip.lastError()));
  if (!ok && chip.lastError() == NNC6521::Error::ReadbackMismatch) {
    initialized = active = rawMode = false;
  continuousDc=false;
    outputArmed=rawOutputAllowed=false;
    applied[0] = applied[1] = false;
  }
}
void shutdown(const char *reason, const NNC6521::Status *fault = nullptr) {
  setBoostOutput(false);
  chip.end();
  // Also force the pin on a parser/transport fault before begin() ever ran.
  digitalWrite(ENABLE_PIN, LOW);
  initialized = active = rawMode = false;
  continuousDc=false;
  outputArmed=rawOutputAllowed=false;
  applied[0] = applied[1] = false;
  CONTROL_SERIAL.print(F("{\"id\":0,\"event\":\"shutdown\",\"reason\":\""));
  CONTROL_SERIAL.print(reason); CONTROL_SERIAL.print('"');
  if (fault) {
    CONTROL_SERIAL.print(F(",\"fault\":{\"analog\":")); CONTROL_SERIAL.print(fault->analog);
    CONTROL_SERIAL.print(F(",\"lead\":")); CONTROL_SERIAL.print(fault->leadOff);
    CONTROL_SERIAL.print(F(",\"wave1\":")); CONTROL_SERIAL.print(fault->waveform1);
    CONTROL_SERIAL.print(F(",\"wave2\":")); CONTROL_SERIAL.print(fault->waveform2);
    CONTROL_SERIAL.print('}');
  }
  CONTROL_SERIAL.println('}');
}
// Managed protection stops AWG/IDAC without discarding waveform configuration.
bool protectionStop(const char *reason, const NNC6521::Status *fault = nullptr) {
  if (!chip.stopAll()) { shutdown("stop_failed", fault); return false; }
  active = false; outputArmed = false; continuousDc=false;
  CONTROL_SERIAL.print(F("{\"id\":0,\"event\":\"stopped\",\"protection\":true,\"running1\":0,\"running2\":0,\"reason\":\""));
  CONTROL_SERIAL.print(reason); CONTROL_SERIAL.print('"');
  if (fault) {
    CONTROL_SERIAL.print(F(",\"fault\":{\"analog\":")); CONTROL_SERIAL.print(fault->analog);
    CONTROL_SERIAL.print(F(",\"lead\":")); CONTROL_SERIAL.print(fault->leadOff);
    CONTROL_SERIAL.print(F(",\"wave1\":")); CONTROL_SERIAL.print(fault->waveform1);
    CONTROL_SERIAL.print(F(",\"wave2\":")); CONTROL_SERIAL.print(fault->waveform2);
    CONTROL_SERIAL.print('}');
  }
  CONTROL_SERIAL.println('}'); return true;
}
void serviceSafety() {
  if (!initialized && !active && !rawMode && !boostEnabled) return;
  uint32_t now = millis();
  if (uint32_t(now - heartbeatAt) >= HEARTBEAT_TIMEOUT) {
    if(boostEnabled){setBoostOutput(false);CONTROL_SERIAL.println(F("{\"id\":0,\"event\":\"boost_off\",\"boost_enabled\":false,\"reason\":\"heartbeat_timeout\"}"));}
    if (rawMode) shutdown("heartbeat_timeout");
    else if (!heartbeatLost) { if(initialized)protectionStop("heartbeat_timeout"); heartbeatLost=true; }
    return;
  }
  if (!active && !rawMode) return;
  if (!continuousDc && uint32_t(now - startedAt) >= durationMs) {
    if (rawMode) { shutdown("duration_elapsed"); return; }
    if (!chip.stopAll()) { shutdown("stop_failed"); return; }
    active = false; outputArmed = false; continuousDc=false;
    CONTROL_SERIAL.println(F("{\"id\":0,\"event\":\"stopped\",\"reason\":\"duration_elapsed\",\"running1\":0,\"running2\":0}"));
    return;
  }
  if (!rawMode && uint32_t(now - polledAt) >= 20) {
    polledAt = now;
    NNC6521::Status s;
    if (!chip.readStatus(s)) shutdown("status_read_failed");
    else if (s.lowVoltage() || s.electrodeOff())
      protectionStop(s.lowVoltage() && s.electrodeOff() ? "low_voltage_and_lead_off" :
               s.lowVoltage() ? "low_voltage" : "lead_off", &s);
  }
}
bool parseUnsigned(const char *s, uint32_t &value) {
  if (!s || *s < '0' || *s > '9') return false;
  errno = 0; char *end = nullptr;
  unsigned long v = strtoul(s, &end, 10);
  if (errno == ERANGE || *end || v > 0xFFFFFFFFUL) return false;
  value = uint32_t(v); return true;
}
bool channelOK(uint32_t c) { return c == 1 || c == 2; }
NNC6521::Channel channel(uint32_t c) { return c == 1 ? NNC6521::Channel::CH1 : NNC6521::Channel::CH2; }
bool idle(uint32_t id) {
  if (!initialized || rawMode) { reply(id, false, "BEGIN required"); return false; }
  if (active) { reply(id, false, "Stop output first"); return false; }
  return true;
}
void resetStaging() {
  continuousDc=false;
  memset(present, 0, sizeof(present));
  applied[0] = applied[1] = false;
  staged[0] = NNC6521::WaveformConfig(); staged[1] = NNC6521::WaveformConfig();
}
#include "CalibrationCommands.h"
#include "ContinuousDC.h"
#include "ManualExtensions.h"
#include "PinCommands.h"
#ifdef NNC6521_TRIM_DIAGNOSTIC
#include "TrimDiagnostics.h"
#endif

void processLine(char *text) {
  char *save = nullptr;
  uint32_t id = 0;
  if (!parseUnsigned(strtok_r(text, " \t", &save), id) || id == 0) { reply(0, false, "Invalid request id"); return; }
  char *cmd = strtok_r(nullptr, " \t", &save);
  if (!cmd) { reply(id, false, "Missing command"); return; }
  uint32_t a[24]; uint8_t n = 0;
  for (char *word = strtok_r(nullptr, " \t", &save); word; word = strtok_r(nullptr, " \t", &save)) {
    if (n == 24 || !parseUnsigned(word, a[n])) { reply(id, false, "Invalid argument"); return; }
    ++n;
  }
#ifdef NNC6521_TRIM_DIAGNOSTIC
  if (trimDiagnosticCommand(id,cmd,a,n)) return;
#endif
  if (pinCommand(id,cmd,a,n)) return;
  if (calibrationCommand(id,cmd,a,n)) return;
  if (continuousDCCommand(id,cmd,a,n)) return;
  if (manualCommand(id,cmd,a,n)) return;
  if (!strcmp(cmd, "HELLO") && n == 0) {
    CONTROL_SERIAL.print(F("{\"id\":")); CONTROL_SERIAL.print(id);
    CONTROL_SERIAL.println(F(",\"ok\":true,\"protocol\":1,\"firmware\":\"NNC6521-C6-Manual-1.9\",\"continuous_dc\":true,\"lead_low\":true,\"pin_config\":true,\"current_pipeline\":1,\"max_samples\":128,\"watchdog_ms\":1500}")); return;
  }
  if (!strcmp(cmd, "HB") && n == 0) { heartbeatAt = millis(); heartbeatLost=false; reply(id, true); return; }
  if (!strcmp(cmd, "END") && n == 0) { shutdown("host_end"); reply(id, true); return; }
  if (!strcmp(cmd, "BEGIN") && n == 5) {
    if (active || rawMode) { reply(id, false, "Stop output first"); return; }
    if (a[0] == 0 || a[0] > 16000000 || a[1] == 0 || a[1] > 10000000 ||
        a[2] > 16000 || a[3] > 1000 || a[4] == 0 || a[4] > 1000) { reply(id, false, "Begin parameter range"); return; }
    NNC6521::BeginOptions o;
    o.spiHz = a[0]; o.sourceClockHz = a[1]; o.readDelayUs = uint16_t(a[2]);
    o.startupDelayMs = uint16_t(a[3]); o.resetPulseMs = uint16_t(a[4]); o.initializeSPI = false;
    if (!prepareControlSPI(o.spiHz)) { reply(id,false,"SPI rate cannot be generated; use 100000..1000000 Hz"); return; }
    resetStaging(); outputArmed=false;
    initialized = chip.begin(o); heartbeatAt = millis(); heartbeatLost=false; libraryReply(id, initialized); return;
  }
  if (!strcmp(cmd, "STOP") && n == 1 && a[0] <= 2) {
    if (rawMode) { shutdown("raw_stop"); reply(id, true); return; }
    bool ok = a[0] == 0 ? chip.stopAll() : chip.stop(channel(a[0]));
    active = chip.isRunning(NNC6521::Channel::CH1) || chip.isRunning(NNC6521::Channel::CH2);
    if (a[0] == 0) outputArmed=false;
    if (!active) continuousDc=false;
    libraryReply(id, ok); return;
  }
  if (!strcmp(cmd, "STATUS") && n == 0) {
    if (!initialized || rawMode) { reply(id, false, "BEGIN required"); return; }
    NNC6521::Status s;
    if (!chip.readStatus(s)) { libraryReply(id, false); return; }
    CONTROL_SERIAL.print(F("{\"id\":")); CONTROL_SERIAL.print(id);
    CONTROL_SERIAL.print(F(",\"ok\":true,\"analog\":")); CONTROL_SERIAL.print(s.analog);
    CONTROL_SERIAL.print(F(",\"lead\":")); CONTROL_SERIAL.print(s.leadOff);
    CONTROL_SERIAL.print(F(",\"wave1\":")); CONTROL_SERIAL.print(s.waveform1);
    CONTROL_SERIAL.print(F(",\"wave2\":")); CONTROL_SERIAL.print(s.waveform2);
    CONTROL_SERIAL.print(F(",\"running1\":")); CONTROL_SERIAL.print(chip.isRunning(NNC6521::Channel::CH1) ? 1 : 0);
    CONTROL_SERIAL.print(F(",\"running2\":")); CONTROL_SERIAL.print(chip.isRunning(NNC6521::Channel::CH2) ? 1 : 0);
    CONTROL_SERIAL.print(F(",\"continuous_dc\":")); CONTROL_SERIAL.print(active && continuousDc ? 1 : 0);
    CONTROL_SERIAL.print(F(",\"applied1\":")); CONTROL_SERIAL.print(applied[0] ? 1 : 0);
    CONTROL_SERIAL.print(F(",\"applied2\":")); CONTROL_SERIAL.print(applied[1] ? 1 : 0);
    CONTROL_SERIAL.println('}'); return;
  }
  if (!strcmp(cmd, "START") && n == 2 && a[0] >= 1 && a[0] <= 4 && a[1] >= 1 && a[1] <= 30000) {
    if (!idle(id)) return;
    if (!outputArmed) { reply(id,false,"Output locked: ARM required after dummy load connection"); return; }
    if ((a[0] != 2 && !applied[0]) || (a[0] != 1 && !applied[1])) { reply(id, false, "Apply waveform first"); return; }
    NNC6521::Status s;
    if (!chip.readStatus(s) || s.lowVoltage() || s.electrodeOff()) { reply(id, false, "Chip fault present"); return; }
    bool ok = a[0] == 3 ? chip.startSynchronized() : a[0] == 4 ?
        (chip.start(NNC6521::Channel::CH1) && chip.start(NNC6521::Channel::CH2)) : chip.start(channel(a[0]));
    if (ok) { active = true; continuousDc=false; heartbeatLost=false; heartbeatAt = startedAt = millis(); durationMs = a[1]; }
    libraryReply(id, ok); return;
  }
  if (!strcmp(cmd, "READ") && n == 2 && a[0] <= 1 && a[1] <= 255) {
    uint8_t value = 0;
    if (!chip.readRegister(a[0] ? NNC6521::Bank::Waveform : NNC6521::Bank::General, uint8_t(a[1]), value)) { libraryReply(id, false); return; }
    CONTROL_SERIAL.print(F("{\"id\":")); CONTROL_SERIAL.print(id);
    CONTROL_SERIAL.print(F(",\"ok\":true,\"value\":")); CONTROL_SERIAL.print(value);
    CONTROL_SERIAL.print(F(",\"bank\":")); CONTROL_SERIAL.print(a[0]);
    CONTROL_SERIAL.print(F(",\"address\":")); CONTROL_SERIAL.print(a[1]); CONTROL_SERIAL.println('}'); return;
  }
  if (!strcmp(cmd, "CLEAR") && (n == 1 || n == 4)) {
    if (a[0] == 0 && n == 1) { libraryReply(id, chip.clearLowVoltageInterrupt()); return; }
    if (a[0] == 1 && n == 1) { libraryReply(id, chip.clearLeadOffInterrupt()); return; }
    if (a[0] == 2 && n == 4 && channelOK(a[1]) && a[2] <= 1 && a[3] <= 1) {
      libraryReply(id, chip.clearWaveformInterrupt(channel(a[1]), a[2], a[3])); return;
    }
  }
  if (!idle(id)) return;
  if (!strcmp(cmd, "CLOCK") && n == 2 && a[0] <= 7 && a[1] <= 1) {
    libraryReply(id, chip.setClock(uint8_t(a[0]), a[1])); return;
  }
  if (!strcmp(cmd, "TICKS") && n == 1) {
    uint32_t value;
    if (!chip.microsecondsToTicks(a[0], value)) { reply(id, false, "Tick conversion overflow"); return; }
    CONTROL_SERIAL.print(F("{\"id\":")); CONTROL_SERIAL.print(id);
    CONTROL_SERIAL.print(F(",\"ok\":true,\"ticks\":")); CONTROL_SERIAL.print(value); CONTROL_SERIAL.println('}'); return;
  }
  if (!strcmp(cmd, "WRESET") && n == 1 && channelOK(a[0])) {
    uint8_t c = uint8_t(a[0] - 1); staged[c] = NNC6521::WaveformConfig();
    memset(present[c], 0, 16); applied[c] = false; reply(id, true); return;
  }
  if (!strcmp(cmd, "DATA") && n >= 3 && n <= 18 && channelOK(a[0]) && a[1] < 128 && a[1] + n - 2 <= 128) {
    for (uint8_t i = 2; i < n; ++i) if (a[i] > 255) { reply(id, false, "Sample range 0..255"); return; }
    uint8_t c = uint8_t(a[0] - 1); applied[c] = false;
    for (uint8_t i = 2; i < n; ++i) {
      uint8_t address = uint8_t(a[1] + i - 2);
      samples[c][address] = uint8_t(a[i]); present[c][address / 8] |= uint8_t(1 << (address % 8));
    }
    reply(id, true); return;
  }
  if (!strcmp(cmd, "WAVE") && n == 22 && channelOK(a[0])) {
    if (a[19]==0 && a[20]==1 && a[21]==0) { reply(id, false, "Positive discharge requires nonzero ticks"); return; }
    const uint32_t maxima[22] = {2,1,1,1,1,65535,65535,65535,0xFFFFFF,65535,8,8,255,255,16,100000,1,65535,65535,63,1,1};
    for (uint8_t i = 0; i < 22; ++i) if (a[i] > maxima[i]) { reply(id, false, "Wave parameter range"); return; }
    if (a[5] == 0 || a[6] == 0 || a[15] == 0 || (a[14] != 1 && a[14] != 2 && a[14] != 4 && a[14] != 8 && a[14] != 16)) { reply(id, false, "Invalid gain or interval"); return; }
    NNC6521::WaveformConfig c;
    c.asymmetric=a[1]; c.positiveEnabled=a[2]; c.negativeEnabled=a[3]; c.sourceBEnabled=a[4];
    c.positiveTicks=uint16_t(a[5]); c.negativeTicks=uint16_t(a[6]); c.restTicks=uint16_t(a[7]);
    c.silentTicks=a[8]; c.phaseDelayTicks=uint16_t(a[9]); c.positiveShift=uint8_t(a[10]); c.negativeShift=uint8_t(a[11]);
    c.positiveOffset=uint8_t(a[12]); c.negativeOffset=uint8_t(a[13]);
    c.gain = a[14] == 1 ? NNC6521::Gain::X1 : a[14] == 2 ? NNC6521::Gain::X2 : a[14] == 4 ? NNC6521::Gain::X4 : a[14] == 8 ? NNC6521::Gain::X8 : NNC6521::Gain::X16;
    c.maxCurrentMicroamps=a[15]; c.alternating=a[16]; c.alternatingPeriodTicks=uint16_t(a[17]); c.alternatingSilentTicks=uint16_t(a[18]);
    c.dischargeTicks=uint8_t(a[19]); c.dischargePositive=a[20]; c.dischargeNegative=a[21];
    staged[a[0]-1]=c; applied[a[0]-1]=false; reply(id, true); return;
  }
  if (!strcmp(cmd, "APPLY") && n == 2 && channelOK(a[0]) && a[1] >= 1 && a[1] <= 128) {
    uint8_t c = uint8_t(a[0]-1); applied[c] = false;
    for (uint8_t i = 0; i < a[1]; ++i) if (!(present[c][i/8] & (1 << (i%8)))) { reply(id, false, "Missing sample data"); return; }
    bool ok = chip.configureWaveform(channel(a[0]), samples[c], size_t(a[1]), staged[c]);
    applied[c] = ok; libraryReply(id, ok); return;
  }
  if (!strcmp(cmd, "LEAD") && (n == 9 || (n == 10 && a[9]<=4095)) && a[0]<=3 && a[1]<=4095 && a[3]>=1 && a[3]<=255 && a[4]<=1023 && a[5]<=1023 && a[6]<=2 && a[7]<=1 && a[8]<=1) {
    NNC6521::LeadOffConfig c;
    c.channelMask=uint8_t(a[0]); c.digitalThreshold=uint16_t(a[1]); c.delayTicks=a[2]; c.countThreshold=uint8_t(a[3]);
    c.vdac1=uint16_t(a[4]); c.vdac2=uint16_t(a[5]); c.checkMode=uint8_t(a[6]); c.delayEnabled=a[7]; c.interruptEnabled=a[8];
    if (n == 10) c.lowThreshold=int16_t(a[9]);
    libraryReply(id, chip.configureLeadOff(c)); return;
  }
  if (!strcmp(cmd, "LVD") && n == 3 && a[0]<=1 && a[1]<=4 && a[2]<=1) {
    libraryReply(id, chip.configureLowVoltage(a[0], static_cast<NNC6521::LvdThreshold>(a[1]), a[2])); return;
  }
  if (!strcmp(cmd, "WIRQ") && n == 5 && channelOK(a[0]) && a[1]<=1 && a[2]<=127 && a[3]<=127 && a[4]<=255) {
    libraryReply(id, chip.configureWaveformInterrupt(channel(a[0]), a[1], uint8_t(a[2]), uint8_t(a[3]), uint8_t(a[4]))); return;
  }
  reply(id, false, "Unknown command or argument range/count");
}
void setup() {
  setBoostOutput(false);
  digitalWrite(ENABLE_PIN, LOW); pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH); pinMode(CS_PIN, OUTPUT);
  setupManualPins();
  // Absorb a USB burst while the bounded parser drains/rejects an oversized line.
  // The 256-byte command limit and safety servicing budget remain unchanged.
  CONTROL_SERIAL.setRxBufferSize(4096);
  CONTROL_SERIAL.begin(115200); // No while(!Serial): safety loop must always run.
}
void loop() {
  serviceSafety();
  // Limit work per loop so serial floods cannot starve watchdog servicing.
  for (uint8_t budget = 0; budget < 32 && CONTROL_SERIAL.available(); ++budget) {
    int b = CONTROL_SERIAL.read(); if (b < 0) break;
    char ch = char(b);
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (discardLine) reply(0, false, "Line too long or invalid byte");
      else if (lineLength) { lineBuffer[lineLength] = 0; serviceSafety(); processLine(lineBuffer); }
      lineLength = 0; discardLine = false;
      serviceSafety();
    } else if (ch < 32 && ch != '\t') discardLine = true;
    else if (!discardLine) {
      if (lineLength + 1 < sizeof(lineBuffer)) lineBuffer[lineLength++] = ch;
      else discardLine = true;
    }
  }
}
