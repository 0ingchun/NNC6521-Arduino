#include <cassert>
#include <vector>
#include "../extras/ch5xx_fullcontrol/bridge/SPI.h"
static uint8_t pins[64]={};
static uint8_t sent=0, readBit=0;
static bool recording=false;
static std::vector<unsigned int> waits;
void pinMode(uint32_t, uint8_t) {}
void digitalWrite(uint32_t pin, uint8_t value) {
  assert(pin<64); pins[pin]=value;
  if (recording && pin==34 && value==HIGH) sent=uint8_t((sent<<1)|pins[35]);
}
int digitalRead(uint32_t pin) { assert(pin==32 && pins[34]==HIGH && readBit<8); return (0xA5>>(7-readBit++))&1; }
void delayMicroseconds(unsigned int us) { waits.push_back(us); }
void delay(unsigned long) {}
int main() {
  SPIClass bus; bus.begin(); assert(pins[34]==LOW);
  bus.beginTransaction(SPISettings(125000,MSBFIRST,SPI_MODE0));
  recording=true; assert(bus.transfer(0x96)==0xA5); bus.endTransaction();
  assert(sent==0x96 && pins[34]==LOW && readBit==8 && waits.size()==16);
  for (auto wait:waits) assert(wait==4);
}
