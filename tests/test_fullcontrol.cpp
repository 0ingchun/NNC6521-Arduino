#include <iostream>
#include <string>
#include "NNC6521.h"
SPIClass SPI;
TestSerial Serial;
static uint32_t fakeTime=0;
static uint8_t pins[1024]={};
void pinMode(uint32_t, uint8_t) {}
void digitalWrite(uint32_t p, uint8_t value) { assert(p<1024); pins[p]=value; }
void delay(unsigned long ms) { fakeTime+=static_cast<uint32_t>(ms); }
void delayMicroseconds(unsigned int) {}
unsigned long millis() { return fakeTime; }
// MSVC does not provide the POSIX name; semantics of strtok_s are equivalent here.
#ifdef _MSC_VER
#define strtok_r strtok_s
#endif
#include "../examples/FullControl/FullControl.ino"

static std::string command(const std::string &request) {
  Serial.output.clear(); Serial.input += request + "\n";
  while (Serial.available()) loop();
  return Serial.output;
}
static void ok(const std::string &request) { assert(command(request).find("\"ok\":true") != std::string::npos); }
static void bad(const std::string &request) { assert(command(request).find("\"ok\":false") != std::string::npos); }
static void configure() {
  ok("1 BEGIN 1000000 2000000 64 10 1");
  ok("2 WRESET 1"); ok("3 DATA 1 0 0 40"); ok("4 APPLY 1 2");
}

int main(int argc, char **argv) {
  setup(); assert(pins[ENABLE_PIN] == LOW);
  if (argc > 1 && std::string(argv[1]) == "--serve") {
    std::string request;
    while (std::getline(std::cin, request)) std::cout << command(request) << std::flush;
    return 0;
  }
  ok("1 HELLO"); bad("2 START 1 500");
  bad("3 BEGIN 1000000 2000000 65536 10 1");
  bad("4 BEGIN -1 2000000 64 10 1"); bad("4294967296 HELLO");
  configure();
  ok("5 WRESET 2"); ok("5 DATA 2 0 0 40"); ok("5 APPLY 2 2");
  ok("5 START 4 500"); ok("5 STOP 1");
  assert(!chip.isRunning(NNC6521::Channel::CH1) && chip.isRunning(NNC6521::Channel::CH2));
  ok("5 STOP 0");
  bad("5 DATA 1 127 1 2"); bad("5 DATA 1 0 256");
  bad("5 APPLY 1 3"); // Missing data invalidates application readiness.
  bad("6 START 1 500"); ok("7 APPLY 1 2");
  ok("8 START 1 30000"); assert(active);
  fakeTime+=1499; loop(); assert(active);
  fakeTime+=1; loop(); assert(!active && pins[ENABLE_PIN]==LOW && !initialized);
  configure(); ok("10 START 1 500"); fakeTime+=500; loop(); assert(!active && !initialized);
  configure(); ok("10 START 1 30000");
  bad("11 CLOCK 1 0"); assert(active); // Bad commands don't reconfigure a running output.
  SPI.general[0x53]=1; fakeTime+=20; loop(); assert(!active && pins[ENABLE_PIN]==LOW);
  configure(); ok("12 RAWARM"); ok("13 WRITE 1 1 7");
  assert(rawMode); fakeTime+=1000; ok("14 HB"); fakeTime+=1000; loop();
  assert(!rawMode && !initialized && pins[ENABLE_PIN]==LOW);
  bad("15 WRITE 1 1 7");
  configure(); fakeTime=0xFFFFFFF0UL; ok("16 START 1 100"); fakeTime+=100; loop();
  assert(!active && pins[ENABLE_PIN]==LOW); // millis wrap-around.
  configure(); ok("17 START 1 1000");
  Serial.input=std::string(400,'9'); while(Serial.available()) loop();
  fakeTime+=1000; loop(); assert(!active);
  assert(command("").find("Line too long") != std::string::npos);
  ok("18 HELLO"); // parser recovers after overflow.
  std::puts("PASS: FullControl framing, ranges, staging, watchdog, duration, fault shutdown, raw expiry, timer wrap");
}
