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
  const uint8_t samples[] = {0, 40};
  NNC6521::WaveformConfig config;
  config.positiveTicks = config.negativeTicks = 200;
  config.restTicks = 20;
  config.silentTicks = 19180;
  config.maxCurrentMicroamps = 2000;
  initialized = chip.configureWaveform(NNC6521::Channel::CH1, samples, sizeof(samples), config);
  config.phaseDelayTicks = 2000; // CH2 offset 1ms at default PCLK.
  if (initialized)
    initialized = chip.configureWaveform(NNC6521::Channel::CH2, samples, sizeof(samples), config);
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
      if (chip.startSynchronized()) {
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
