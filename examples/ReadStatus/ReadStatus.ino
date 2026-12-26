#include <NNC6521.h>

#include <NNC6521ExamplePins.h>
NNC6521 chip(CS_PIN, ENABLE_PIN, RESET_PIN);
bool initialized = false;

void setup() {
  Serial.begin(115200);
  initialized = chip.begin();
  if (!initialized) {
    Serial.println(NNC6521::errorText(chip.lastError()));
    return;
  }
  initialized = chip.configureLowVoltage(true);
  Serial.println(initialized ? F("Initialized. Both outputs are disabled.") :
                              F("Low-voltage configuration failed."));
}

void loop() {
  if (!initialized) return;
  static unsigned long last = 0;
  if (millis() - last < 1000) return;
  last = millis();
  NNC6521::Status status;
  if (!chip.readStatus(status)) return;
  Serial.print(F("Analog=0x")); Serial.print(status.analog, HEX);
  Serial.print(F(" LeadOff=0x")); Serial.println(status.leadOff, HEX);
  // Status reporting only. No waveform is configured or started by this sketch.
}
