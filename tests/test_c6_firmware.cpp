#include <iostream>
#include <string>
#include "NNC6521.h"
SPIClass SPI;TestSerial Serial;
static uint32_t fakeTime=0;static uint8_t pins[1024]={},pinModes[1024]={};
void pinMode(uint32_t p,uint8_t mode){assert(p<1024);pinModes[p]=mode;}
void digitalWrite(uint32_t p,uint8_t v){assert(p<1024);pins[p]=v;}
int digitalRead(uint32_t p){return pins[p];}
void delay(unsigned long ms){fakeTime+=static_cast<uint32_t>(ms);}
void delayMicroseconds(unsigned int){}
unsigned long millis(){return fakeTime;}
unsigned long micros(){return fakeTime*1000UL;}
void noInterrupts(){}void interrupts(){}
uint32_t digitalPinToInterrupt(uint32_t p){return p;}
void attachInterrupt(uint32_t,void(*)(),int){}
void detachInterrupt(uint32_t){}
#define CHANGE 3
#define ARDUINO_ISR_ATTR
#ifdef _MSC_VER
#define strtok_r strtok_s
#endif
#include "../examples/ESP32C6Bringup/ESP32C6Bringup.ino"
static std::string command(const std::string &s){Serial.output.clear();Serial.input+=s+"\n";while(Serial.available())loop();return Serial.output;}
static void ok(const std::string &s){auto r=command(s);if(r.find("\"ok\":true")==std::string::npos){std::cerr<<s<<" -> "<<r;assert(false);}}
static void bad(const std::string &s){assert(command(s).find("\"ok\":false")!=std::string::npos);}
static void begin(){ok("1 BEGIN 1000000 2000000 100 20 5");}
int main(){
 setup();assert(pins[10]==0 && pins[15]==0);ok("1 HELLO");
 bad("1 BEGIN 10000 2000000 100 20 5");begin();
 ok("1 LEAD 1 160 20 2 4 4 2 1 1 291");
 assert(SPI.general[0x33]==0x23 && SPI.general[0x34]==1 && SPI.general[0x31]==160);
 bad("1 LEAD 1 160 20 2 4 4 2 1 1 4096");
 ok("1 LEAD 1 32 20 2 4 4 2 1 1");
 assert(SPI.general[0x33]==32 && SPI.general[0x34]==0);
 ok("1 LEAD 0 160 20 2 4 4 1 1 0");
 assert(SPI.general[0x33]==0 && SPI.general[0x34]==0);
 bad("1 WAVE 1 0 1 1 1 500 500 20 200 0 0 0 0 0 1 10000 0 0 0 0 1 0");
 assert(!active && !outputArmed && initialized);
 ok("1 WRESET 1");ok("1 DATA 1 0 0 0");ok("1 APPLY 1 2");
 bad("1 START 1 500");assert(!active && !outputArmed);
 bad("1 RAWARM 1000 1");
 ok("1 RAWARM 1000 0");
 for(auto s:{"1 WRITE 0 3 1","1 WRITE 0 65 8","1 WRITE 0 66 8","1 WRITE 1 1 1","1 WRITE 1 65 1","1 MASK 0 3 1 1"})bad(s);
 ok("1 WRITE 0 2 3");ok("1 WRITE 0 2 4");assert(SPI.general[2]==4);
 bad("1 RAWARM 1000 0");bad("1 WRITE 0 4 0");
 fakeTime+=1000;loop();assert(!rawMode && pins[10]==0 && !outputArmed);
 begin();ok("1 RAWARM 30000 0");fakeTime+=1500;loop();assert(!rawMode && pins[10]==0);
 begin();ok("1 ARM 1");ok("1 RAWARM 1000 1");ok("1 WRITE 1 1 7");assert(rawOutputAllowed && SPI.wave[1]==7);
 ok("1 END");assert(!outputArmed && pins[10]==0);
 begin();ok("1 WRESET 1");ok("1 DATA 1 0 0 0");ok("1 APPLY 1 2");ok("1 ARM 1");ok("1 START 1 100");assert(active);
 fakeTime+=100;loop();assert(!active && pins[10]==1 && initialized && applied[0] && !outputArmed);
 assert(!(SPI.wave[1]&1) && !(SPI.wave[0x41]&1) && !(SPI.general[3]&1));
 assert(!(SPI.general[0x41]&8) && !(SPI.general[0x42]&8));
 assert(Serial.output.find("\"event\":\"stopped\"")!=std::string::npos);
 // Start again without BEGIN, WRESET, DATA or APPLY.
 ok("1 ARM 1");ok("1 START 1 100");assert(active);
 fakeTime+=100;loop();assert(!active && initialized && applied[0]);
 // Managed heartbeat protection retains configuration and never auto-restarts.
 fakeTime+=1500;loop();assert(initialized && pins[10]==1 && applied[0] && !active && !outputArmed);
 Serial.output.clear();fakeTime+=20;loop();assert(Serial.output.empty());
 ok("1 HB");assert(!active);ok("1 ARM 1");ok("1 START 1 100");
 fakeTime+=1500;loop();assert(initialized && !active && applied[0] && pins[10]==1);
 // A manual restart without an intervening HB must re-arm heartbeat protection.
 ok("1 ARM 1");ok("1 START 1 30000");assert(active && !heartbeatLost);
 fakeTime+=1500;loop();assert(!active && initialized && applied[0]);
 begin();ok("1 WRESET 1");ok("1 DATA 1 0 0 0");ok("1 APPLY 1 2");
 ok("1 WRESET 2");ok("1 DATA 2 0 0 0");ok("1 APPLY 2 2");
 ok("1 ARM 1");ok("1 START 3 100");fakeTime+=100;loop();
 assert(!active && initialized && applied[0] && applied[1] && !(SPI.general[3]&1));
 ok("1 ARM 1");ok("1 START 4 100");fakeTime+=100;loop();assert(!active && initialized);
 // A stop readback failure must fall back to the hardware enable pin.
 ok("1 ARM 1");ok("1 START 1 100");SPI.corruptAddress=1;SPI.corruptBank=0x40;
 fakeTime+=100;loop();assert(!initialized && pins[10]==0 && !applied[0]);
 SPI.corruptAddress=SPI.corruptBank=-1;
 begin();ok("1 RAWARM 30000 0");SPI.wave[0x28]=0x18;
 ok("1 MASK 1 40 1 1");assert(SPI.wave[0x28]==0x18); // Translate read-enable bit3 to write-enable bit0.
 ok("1 MASK 1 40 2 2");assert(SPI.wave[0x28]==8); // Clear first flag, keep interrupt enabled.
 ok("1 RESET");assert(!initialized && !rawMode && pins[10]==0);
 // Protection keeps configuration and captures fault evidence.
 begin();ok("1 WRESET 1");ok("1 DATA 1 0 0 0");ok("1 APPLY 1 2");ok("1 ARM 1");ok("1 START 1 500");
 SPI.general[0x3A]=0x11;Serial.output.clear();fakeTime+=21;loop();
 assert(initialized && pins[10]==1 && applied[0] && !active && !outputArmed);
 assert(Serial.output.find("\"reason\":\"lead_off\"")!=std::string::npos);
 assert(Serial.output.find("\"lead\":17")!=std::string::npos);
 assert(Serial.output.find("\"protection\":true")!=std::string::npos);
 assert(!(SPI.wave[1]&1) && !(SPI.general[3]&1) && !(SPI.general[0x41]&9));
 ok("1 ARM 1");bad("1 START 1 500");assert(initialized && applied[0]);
 ok("1 CLEAR 1");ok("1 START 1 500");assert(active);
 SPI.general[0x53]=1;Serial.output.clear();fakeTime+=21;loop();
 assert(initialized && applied[0] && pins[10]==1 && !active);
 assert(Serial.output.find("\"reason\":\"low_voltage\"")!=std::string::npos);
 ok("1 CLEAR 0");ok("1 ARM 1");ok("1 START 1 500");assert(active);
 SPI.general[0x3A]=0x11;SPI.corruptAddress=1;SPI.corruptBank=0x40;
 fakeTime+=21;loop();assert(!initialized && pins[10]==0);
 SPI.corruptAddress=SPI.corruptBank=-1;
 pins[18]=1;onIntbChange();pins[18]=0;onIntbChange();assert(irqRises==1 && irqFalls==1);ok("1 IRQ 1");assert(!irqRises && !irqFalls);
 for(unsigned ch=0;ch<2;++ch)for(unsigned i=0;i<25;++i){unsigned addr=6+50*ch+2*i;SPI.otp[addr]=0x48;SPI.otp[addr+1]=0x71;} // 29000
 begin();ok("1 CALINFO");assert(Serial.output.find("\"layout\":2")!=std::string::npos);
 ok("1 WRESET 1");ok("1 DATA 1 0 0 64 128 255");ok("1 CALAPPLY 1 4 10000");
 assert(applied[0] && !active && !outputArmed && SPI.ram[0][3]==172 && SPI.wave[0x31]==0x30);
 assert(Serial.output.find("\"coefficient_na\":29000")!=std::string::npos);
 bad("1 CALAPPLY 1 4 999");assert(initialized && !active && !applied[0]);
 ok("1 CALAPPLY 1 4 5000");ok("1 ARM 1");ok("1 START 1 100");bad("1 CALAPPLY 1 4 5000");
 ok("1 STOP 0");ok("1 END");
 // OTP-calibrated 100mA may require full-scale codes above the raw nominal ceiling.
 for(unsigned ch=0;ch<2;++ch)for(unsigned i=0;i<25;++i){unsigned addr=6+50*ch+2*i;SPI.otp[addr]=uint8_t(24485);SPI.otp[addr+1]=uint8_t(24485>>8);}
 begin();ok("1 WRESET 1");ok("1 DATA 1 0 255");ok("1 CALAPPLY 1 1 100000");
 assert(applied[0] && !active && !outputArmed && SPI.ram[0][0]==255 && SPI.wave[0x31]==0);
 assert(Serial.output.find("\"coefficient_na\":24485")!=std::string::npos);
 bad("1 CALAPPLY 1 1 100001");assert(!active && !applied[0]);ok("1 END");
 for(unsigned ch=0;ch<2;++ch)for(unsigned i=0;i<25;++i){unsigned addr=6+50*ch+2*i;SPI.otp[addr]=0x48;SPI.otp[addr+1]=0x71;}
 // Continuous DC is separate from the timed waveform API; no periodic restart.
 begin();bad("1 DCSTART 1");
 ok("1 WRESET 1");ok("1 DATA 1 0 255");ok("1 APPLY 1 1");ok("1 ARM 1");
 bad("1 DCSTART 1"); // Default waveform has two phases and gaps.
 ok("1 WAVE 1 0 1 0 1 20000 20000 0 0 0 0 0 0 0 1 100000 0 0 0 0 0 0");
 ok("1 CALAPPLY 1 1 1000");
 ok("1 LEAD 1 32 240 2 2 2 0 1 1");bad("1 DCSTART 1");
 ok("1 LEAD 0 32 240 2 2 2 0 1 1");ok("1 DCSTART 1");
 assert(active && continuousDc && durationMs==0);
 for(int i=0;i<140;++i){fakeTime+=250;ok("1 HB");assert(active && continuousDc);}
 bad("1 WRESET 1");assert(active && continuousDc);
 ok("1 STOP 0");assert(!active && !continuousDc && initialized && applied[0]);
 ok("1 ARM 1");ok("1 DCSTART 1");fakeTime+=1500;loop();
 assert(!active && !continuousDc && initialized && applied[0] && !outputArmed);
 ok("1 HB");assert(!active);ok("1 ARM 1");ok("1 DCSTART 1");
 SPI.general[0x53]=1;fakeTime+=21;loop();assert(!active && !continuousDc && initialized);
 ok("1 CLEAR 0");
 ok("1 WRESET 2");ok("1 DATA 2 0 255");
 ok("1 WAVE 2 0 0 1 1 20000 20000 0 0 0 0 0 0 0 1 100000 0 0 0 0 0 0");
 ok("1 CALAPPLY 2 1 1000");ok("1 ARM 1");ok("1 DCSTART 2");
 assert((SPI.wave[0x40]&0x80) && (SPI.wave[0x40]&2) && active && continuousDc);
 ok("1 STOP 2");assert(initialized && applied[1] && !continuousDc);
 ok("1 ARM 1");ok("1 START 2 100");assert(!continuousDc);fakeTime+=100;loop();assert(!active);
 ok("1 END");assert(!continuousDc && pins[10]==0);
 // Runtime routing validates atomically, rebinds SPI and the chip, and never auto-enables BOOST.
 ok("1 PININFO");assert(BOOST_PIN==255 && !boostEnabled);bad("1 BOOST 1");
 begin();bad("1 PINSET 21 18 15 10 7 6 2 21");assert(initialized && ENABLE_PIN==10);
 bad("1 PINSET 12 18 15 10 7 6 2 22");bad("1 PINSET 21 18 15 10 7 6 2 30");
 bad("1 PINSET 21 18");assert(initialized);
 ok("1 PINSET 4 5 8 9 18 20 21 22");assert(!initialized && !applied[0] && !applied[1]);
 assert(CS_PIN==4 && INTB_PIN==5 && RESET_PIN==8 && ENABLE_PIN==9 && !pins[9] && !pins[8] && !pins[22]);
 ok("1 BOOST 1");assert(boostEnabled && pins[22] && !initialized && !active);
 fakeTime+=1500;loop();assert(!boostEnabled && !pins[22] && !initialized);
 ok("1 BOOST 1");begin();assert(SPI.sclkPin==20 && SPI.mosiPin==18 && SPI.misoPin==21 && SPI.csPin==4 && pins[9]);
 ok("1 PINSET 4 5 8 9 18 20 21 22");assert(initialized && boostEnabled); // Same routing is a no-op.
 ok("1 WRESET 1");ok("1 DATA 1 0 1");ok("1 APPLY 1 1");ok("1 ARM 1");ok("1 START 1 1000");
 bad("1 PINSET 21 18 15 10 7 6 2 22");assert(active && CS_PIN==4);
 bad("1 BOOST 1");assert(active && boostEnabled);
 ok("1 BOOST 0");assert(!active && initialized && applied[0] && !boostEnabled && !pins[22] && pins[9]);
 ok("1 RAWARM 1000 0");bad("1 BOOST 1");bad("1 PINSET 21 18 15 10 7 6 2 22");assert(rawMode);
 ok("1 END");ok("1 BOOST 1");ok("1 END");assert(!boostEnabled && !pins[22]);
 ok("1 BOOST 1");ok("1 PINSET 21 18 15 10 7 6 2 23");assert(!pins[22] && pinModes[22]==OUTPUT && !pins[23] && !initialized);
 ok("1 BOOST 1");ok("1 PINSET 21 18 15 10 7 6 2 255");assert(!pins[23] && pinModes[23]==OUTPUT && BOOST_PIN==255 && !boostEnabled);
 bad("1 BOOST 2");bad("1 BOOST 1");begin();assert(pins[10] && SPI.sclkPin==6 && SPI.mosiPin==7 && SPI.misoPin==2);
 ok("1 INFO");assert(Serial.output.find("\"cs\":21")!=std::string::npos);ok("1 END");
 for(unsigned i=0;i<128;++i)SPI.otp[i]=0;
 begin();ok("1 WRESET 2");ok("1 DATA 2 0 255");bad("1 CALAPPLY 2 1 5000");assert(initialized && !active);
 ok("1 CALAPPLY 2 1 5000 1 0");assert(Serial.output.find("\"source\":3")!=std::string::npos && Serial.output.find("\"calibrated\":false")!=std::string::npos);
 assert(applied[1] && !active && initialized);ok("1 END");
 for(unsigned c=0;c<2;++c)for(unsigned i=0;i<25;++i){SPI.otp[6+c*50+i*2]=0x20;SPI.otp[7+c*50+i*2]=0x4E;}
 begin();ok("1 WRESET 2");ok("1 DATA 2 0 255");bad("1 CALAPPLY 2 1 100000");assert(initialized && !active);
 ok("1 CALAPPLY 2 1 100000 0 1");assert(Serial.output.find("\"clipped\":true")!=std::string::npos && Serial.output.find("81600000")!=std::string::npos);
 assert(!active && applied[1]);ok("1 END");
 std::puts("PASS: C6 parser/output lock/raw write gates/expiry/heartbeat/W1C/reset/IRQ/continuous DC/current policies");
}
