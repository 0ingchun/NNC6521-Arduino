#pragma once
#ifndef NNC6521_C6_HOST_TEST
#include <esp32-hal-spi.h>
#endif
// Runtime selection is session-local; reset restores these defaults.
uint32_t CS_PIN=21, ENABLE_PIN=10, RESET_PIN=15, INTB_PIN=18;
// Optional build override for a known board whose BOOST enable must be held low at boot.
#ifndef NNC6521_C6_DEFAULT_BOOST_PIN
#define NNC6521_C6_DEFAULT_BOOST_PIN 255
#endif
uint32_t MOSI_PIN=7, SCLK_PIN=6, MISO_PIN=2, BOOST_PIN=NNC6521_C6_DEFAULT_BOOST_PIN;
bool boostEnabled=false, controlSpiStarted=false;
#define CONTROL_SERIAL Serial
#define CONTROL_SPI SPI
uint32_t configuredSpiHz=0;
inline bool controlPinAllowed(uint32_t pin) {
  // Preserve USB Serial/JTAG, UART0 and flash connectivity.
  return pin<=23 && pin!=12 && pin!=13 && pin!=16 && pin!=17;
}
inline void setBoostOutput(bool enabled) {
  if(BOOST_PIN!=255) { digitalWrite(BOOST_PIN,enabled?HIGH:LOW);pinMode(BOOST_PIN,OUTPUT); }
  boostEnabled=enabled && BOOST_PIN!=255;
}
inline void releaseControlSPI() {
  if(controlSpiStarted)CONTROL_SPI.end();
  controlSpiStarted=false;configuredSpiHz=0;
}
inline bool prepareControlSPI(uint32_t hz) {
  if(hz<100000 || hz>16000000)return false;
#ifdef NNC6521_C6_HOST_TEST
  CONTROL_SPI.begin(SCLK_PIN,MISO_PIN,MOSI_PIN,CS_PIN);controlSpiStarted=true;configuredSpiHz=hz;return true;
#else
  if(!controlSpiStarted){CONTROL_SPI.begin(SCLK_PIN,MISO_PIN,MOSI_PIN,CS_PIN);controlSpiStarted=true;}
  CONTROL_SPI.beginTransaction(SPISettings(hz,MSBFIRST,SPI_MODE0));CONTROL_SPI.endTransaction();
  configuredSpiHz=spiClockDivToFrequency(nullptr,CONTROL_SPI.getClockDivider());
  return configuredSpiHz==hz && hz>=100000 && hz<=16000000;
#endif
}
