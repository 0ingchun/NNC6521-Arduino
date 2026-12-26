#pragma once
// Minimal, project-local Arduino API bridge for the WCH CH57/58/59 SDK.
// Not an Arduino board core. Does not include/start a BLE stack.
#include <stdint.h>
#include <stddef.h>
extern "C" {
#if defined(CH59X)
#include "CH59x_common.h"
#elif defined(CH57X)
#include "CH57x_common.h"
#else
#include "CH58x_common.h"
#endif
}
#define F(s) (s)
static const uint8_t LOW=0, HIGH=1, INPUT=0, OUTPUT=1;
void pinMode(uint32_t pin, uint8_t mode);
void digitalWrite(uint32_t pin, uint8_t value);
int digitalRead(uint32_t pin);
unsigned long millis();
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
void initializeBridgeClock();

class BridgeSerial {
public:
  void begin(uint32_t baud);
  int available();
  int read();
  void print(const char *s);
  void print(char c);
  void print(unsigned long value);
  void print(unsigned int value) { print(static_cast<unsigned long>(value)); }
  void print(int value) { print(static_cast<unsigned long>(value)); }
  void print(unsigned char value) { print(static_cast<unsigned long>(value)); }
  void println(const char *s) { print(s); print('\n'); }
  void println(char c) { print(c); print('\n'); }
};
extern BridgeSerial Serial;
