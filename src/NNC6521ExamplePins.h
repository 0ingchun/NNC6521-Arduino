#pragma once
#include <NNC6521.h>

// Example wiring only, never automatic board detection of your physical wiring.
// Override ALL three macros before including this header for another board.
#ifndef NNC6521_CS_PIN
#if defined(ARDUINO_ARCH_STM32) || defined(ARDUINO_ARCH_CH32V) || defined(ARDUINO_ARCH_CH32)
#define NNC6521_CS_PIN PA4
#define NNC6521_ENABLE_PIN PB0
#define NNC6521_RESET_PIN PB1
#elif defined(ARDUINO_ARCH_ESP32)
#define NNC6521_CS_PIN 5
#define NNC6521_ENABLE_PIN 27
#define NNC6521_RESET_PIN 26
#elif defined(ARDUINO_ARCH_ESP8266)
// GPIO numbers, not NodeMCU D labels. Hardware SPI: 14/12/13.
#define NNC6521_CS_PIN 4
#define NNC6521_ENABLE_PIN 5
#define NNC6521_RESET_PIN 16
#elif defined(ARDUINO_ARCH_RP2040)
// Earle Philhower Pico/Pico2 default SPI0: SCK18, MISO16, MOSI19.
#define NNC6521_CS_PIN 17
#define NNC6521_ENABLE_PIN 20
#define NNC6521_RESET_PIN 21
#elif defined(ARDUINO_ARCH_NRF52) || defined(ARDUINO_ARCH_NRF5) || defined(ARDUINO_ARCH_nRF5)
// Arduino logical pins, NOT raw Nordic P0.xx/P1.xx numbers.
#define NNC6521_CS_PIN 10
#define NNC6521_ENABLE_PIN 9
#define NNC6521_RESET_PIN 6
#else
#define NNC6521_CS_PIN 10
#define NNC6521_ENABLE_PIN 9
#define NNC6521_RESET_PIN 8
#endif
#endif
#if !defined(NNC6521_ENABLE_PIN) || !defined(NNC6521_RESET_PIN)
#error "Define CS, ENABLE and RESET pin macros together"
#endif
static const NNC6521::Pin CS_PIN = NNC6521_CS_PIN;
static const NNC6521::Pin ENABLE_PIN = NNC6521_ENABLE_PIN;
static const NNC6521::Pin RESET_PIN = NNC6521_RESET_PIN;
