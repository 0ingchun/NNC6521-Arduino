#pragma once
// Edit these overrides to match the actual board before uploading.
// #define NNC6521_CS_PIN PA4
// #define NNC6521_ENABLE_PIN PB0
// #define NNC6521_RESET_PIN PB1
#include <NNC6521ExamplePins.h>

// On STM32/CH32 this usually means a UART, not a USB CDC port.
// Change to Serial1/SerialUSB only if supported and wired on your board.
#define CONTROL_SERIAL Serial
#define CONTROL_SPI SPI

inline void prepareControlSPI() {
  // Optional bus pin configuration belongs here, before begin():
  // STM32duino: SPI.setMOSI(PA7); SPI.setMISO(PA6); SPI.setSCLK(PA5);
  // ESP32: SPI.begin(18, 19, 23, CS_PIN); and remove the generic begin below.
  CONTROL_SPI.begin();
}
