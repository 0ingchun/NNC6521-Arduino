#include <NNC6521.h>

#include <NNC6521ExamplePins.h>
NNC6521 chip(CS_PIN, ENABLE_PIN, RESET_PIN);
bool initialized = false;
bool running = false;
unsigned long startedAt = 0;

void setup() {
  Serial.begin(115200);
  if (!chip.begin() || !chip.configureLowVoltage(true)) {
    Serial.println(NNC6521::errorText(chip.lastError()));
    chip.end();
    return;
  }
  uint8_t samples[128];
  // Nonzero portion: code 40 for 120us; code 20 for 240us (PCLK=2MHz).
  // Equal nominal charge here does not replace measured charge-balance verification.
  for (uint8_t i = 0; i < 64; ++i) {
    samples[i] = (i < 4) ? 0 : 40;
    samples[64 + i] = (i < 4) ? 0 : 20;
  }
  NNC6521::WaveformConfig config;
  config.asymmetric = true;
  config.positiveTicks = 4;
  config.negativeTicks = 8;
  config.maxCurrentMicroamps = 2000;
  initialized = chip.configureWaveform(NNC6521::Channel::CH1, samples, sizeof(samples), config);
  if (!initialized) {
    Serial.println(NNC6521::errorText(chip.lastError()));
    chip.end();
    return;
  }
  Serial.println(F("Output OFF. Bench load only. Send s to start, x to stop."));
}

void loop() {
  if (!initialized) return;
  if (Serial.available()) {
    char command = char(Serial.read());
    if (command == 's' && !running) {
      NNC6521::Status status;
      if (!chip.readStatus(status) || status.lowVoltage() || status.electrodeOff()) {
        Serial.println(F("Fault present; output remains disabled."));
        return;
      }
      if (chip.start(NNC6521::Channel::CH1)) {
        running = true;
        startedAt = millis();
        Serial.println(F("Started. Automatic stop in 500 ms."));
      } else {
        Serial.println(NNC6521::errorText(chip.lastError()));
        chip.end();
        initialized = false;
      }
    } else if (command == 'x') {
      if (!chip.stopAll()) {
        Serial.println(NNC6521::errorText(chip.lastError()));
        chip.end();
        initialized = false;
      }
      running = false;
    }
  }
  if (running) {
    NNC6521::Status status;
    bool fault = !chip.readStatus(status) || status.lowVoltage() || status.electrodeOff();
    if (fault || millis() - startedAt >= 500) {
      if (!chip.stopAll()) {
        Serial.println(NNC6521::errorText(chip.lastError()));
        chip.end();
        initialized = false;
      }
      running = false;
      Serial.println(fault ? F("Stopped: fault.") : F("Stopped: timeout."));
      // A fault requires reset/reinitialization and investigation, never automatic restart.
      if (fault) { chip.end(); initialized = false; }
    }
  }
}
