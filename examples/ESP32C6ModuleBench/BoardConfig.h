#pragma once
#ifndef NNC6521_C6_HOST_TEST
#include <esp32-hal-spi.h>
#endif
constexpr uint32_t CS_PIN=21, ENABLE_PIN=10, RESET_PIN=15, INTB_PIN=18;
// External bench supply; keep the former active-high boost enable off.
constexpr uint32_t BOOST_PIN=22;
#define CONTROL_SERIAL Serial
#define CONTROL_SPI SPI
uint32_t configuredSpiHz=0;
inline bool prepareControlSPI(uint32_t hz) {
#ifdef NNC6521_C6_HOST_TEST
  CONTROL_SPI.begin();configuredSpiHz=hz;return hz>=100000 && hz<=16000000;
#else
  static bool started=false;
  if(!started){CONTROL_SPI.begin(6,2,7,CS_PIN);started=true;}
  CONTROL_SPI.beginTransaction(SPISettings(hz,MSBFIRST,SPI_MODE0));CONTROL_SPI.endTransaction();
  configuredSpiHz=spiClockDivToFrequency(nullptr,CONTROL_SPI.getClockDivider());
  return configuredSpiHz==hz && hz>=100000 && hz<=16000000;
#endif
}
