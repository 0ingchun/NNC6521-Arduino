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
  const uint8_t envelope[] = {0, 10, 20, 30, 40, 30, 20, 10};
  NNC6521::WaveformConfig config;
  config.negativeEnabled = false; // Positive phase defines the envelope.
  config.alternating = true;
  config.alternatingPeriodTicks = 200;
  config.alternatingSilentTicks = 20;
  config.positiveTicks = 2000;
  config.restTicks = 0;
  config.silentTicks = 2000;
  config.maxCurrentMicroamps = 2000;
  initialized = chip.configureWaveform(NNC6521::Channel::CH1, envelope, sizeof(envelope), config);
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
